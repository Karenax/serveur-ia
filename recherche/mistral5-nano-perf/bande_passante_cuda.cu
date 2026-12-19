// Kiara research - sonde de bande passante CUDA (independante de Maya/NemoChonk)
//
// Objet : mesurer la bande passante memoire d'un GPU avec des transferts groupes et des
// events CUDA, sans dependre du moteur ni de NVML. Sert de reference pour interpreter les
// traces CUPTI : un debit HtoD/DtoH faible dans la trace n'est pas forcement un defaut du
// moteur si la sonde donne le meme ordre de grandeur.
//
// Perimetre memoire volontairement borne (aucun malloc demesure) :
//   - 256 MiB de memoire hote *pinned* (cudaHostAlloc)        -> 256 MiB de RAM verrouillee
//   - 2 x 256 MiB de memoire device                          -> 512 MiB de VRAM
//   - payload par transfert : 256 MiB (plafond, non depassable)
//
// Protocole :
//   - un seul flux (stream 0), transferts asynchrones enchaines entre deux events ;
//   - echauffement (`--warmup`, 2 repetitions par sens) puis `--reps` repetitions (5 par
//     defaut) de `--transferts` transferts groupes (8 par defaut) pour chaque sens ;
//   - HtoD : hote pinned -> device A ; DtoD : device A -> device B ; DtoH : device B -> hote ;
//   - le contenu est verifie une fois en fin de parcours (motif 0xA5 sur tout le payload).
//
// Debits publies :
//   - GB/s payload = octets utiles / duree (1 GB = 1e9 octets, convention PCIe) ;
//   - GB/s lecture+ecriture = 2 x payload / duree : HtoD lit l'hote et ecrit le device,
//     DtoH lit le device et ecrit l'hote, DtoD lit et ecrit le device. C'est le debit
//     agrege du lien, pas une seconde mesure independante.
//
// Le GPU doit etre le RTX 4080 en ordinal 0 (`CUDA_VISIBLE_DEVICES=0` cote appelant).
// Sans `--allow-any-gpu`, la sonde refuse un autre adaptateur : un chiffre de bande
// passante releve sur une autre carte n'a pas de sens pour cette campagne.
//
// Compilation (CUDA 12.4 + MSVC, sans execution) :
//   call "...\VC\Auxiliary\Build\vcvars64.bat"
//   nvcc -O3 -std=c++17 -arch=sm_89 -o bande_passante_cuda.exe bande_passante_cuda.cu
//
// Aucun transfert n'est lance a la compilation. L'execution est une decision separee :
// la campagne NemoChonk en cours ne doit pas etre perturbee par cette sonde.

#include <cuda_runtime.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {

constexpr size_t kMio = 1024ull * 1024ull;
constexpr size_t kPayloadMax = 256ull * kMio;   // plafond RAM pinned et par buffer device
constexpr int    kTransfertsDefaut = 8;         // transferts groupes par repetition et par sens
constexpr int    kRepsDefaut = 5;
constexpr int    kWarmupDefaut = 2;
constexpr unsigned char kMotif = 0xA5;

struct Options {
    size_t payload = kPayloadMax;
    int transferts = kTransfertsDefaut;
    int reps = kRepsDefaut;
    int warmup = kWarmupDefaut;
    int device = 0;
    bool allow_any_gpu = false;
    bool json = false;
};

struct Statistiques {
    double mediane_ms = 0.0;
    double min_ms = 0.0;
    double max_ms = 0.0;
    double gbps_payload = 0.0;
    double gbps_lecture_ecriture = 0.0;
};

void verifier(cudaError_t code, const char * appel, const char * fichier, int ligne) {
    if (code == cudaSuccess) {
        return;
    }
    std::fprintf(stderr, "ERREUR CUDA %s (%s) a %s:%d\n", cudaGetErrorName(code),
                 cudaGetErrorString(code), fichier, ligne);
    std::exit(2);
}

#define CUDA_VERIF(appel) verifier((appel), #appel, __FILE__, __LINE__)

double mediane(std::vector<double> valeurs) {
    if (valeurs.empty()) {
        return 0.0;
    }
    const size_t milieu = valeurs.size() / 2;
    std::nth_element(valeurs.begin(), valeurs.begin() + milieu, valeurs.end());
    double m = valeurs[milieu];
    if (valeurs.size() % 2 == 0) {
        const double bas = *std::max_element(valeurs.begin(), valeurs.begin() + milieu);
        m = 0.5 * (m + bas);
    }
    return m;
}

double gbps(size_t octets, double ms) {
    return ms > 0.0 ? static_cast<double>(octets) / (ms * 1e6) : 0.0;
}

void afficher_aide(const char * nom) {
    std::printf(
        "usage : %s [--payload-mib N] [--transferts N] [--reps N] [--warmup N]\n"
        "          [--device N] [--allow-any-gpu] [--json]\n"
        "  --payload-mib  taille par transfert en MiB (defaut 256, plafond 256)\n"
        "  --transferts   transferts groupes par repetition et par sens (defaut 8)\n"
        "  --reps         repetitions mesurees (defaut 5)\n"
        "  --warmup       repetitions d'echauffement (defaut 2)\n"
        "  --device       ordinal CUDA (defaut 0 ; RTX 4080 attendu)\n"
        "  --allow-any-gpu  accepter un autre GPU que le RTX 4080 (non recommande)\n"
        "  --json         resume final en JSON sur stdout\n",
        nom);
}

bool lire_options(int argc, char ** argv, Options & o) {
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        auto valeur = [&](const char * nom) -> const char * {
            if (i + 1 >= argc) {
                std::fprintf(stderr, "%s attend une valeur\n", nom);
                return nullptr;
            }
            return argv[++i];
        };
        if (arg == "--help" || arg == "-h") {
            afficher_aide(argv[0]);
            return false;
        } else if (arg == "--payload-mib") {
            const char * v = valeur("--payload-mib");
            if (!v) { return false; }
            const long long mib = std::atoll(v);
            if (mib <= 0 || static_cast<size_t>(mib) * kMio > kPayloadMax) {
                std::fprintf(stderr, "--payload-mib doit etre entre 1 et %zu\n",
                             kPayloadMax / kMio);
                return false;
            }
            o.payload = static_cast<size_t>(mib) * kMio;
        } else if (arg == "--transferts") {
            const char * v = valeur("--transferts");
            if (!v) { return false; }
            o.transferts = std::atoi(v);
            if (o.transferts < 1 || o.transferts > 1024) {
                std::fprintf(stderr, "--transferts doit etre entre 1 et 1024\n");
                return false;
            }
        } else if (arg == "--reps") {
            const char * v = valeur("--reps");
            if (!v) { return false; }
            o.reps = std::atoi(v);
            if (o.reps < 1 || o.reps > 1000) {
                std::fprintf(stderr, "--reps doit etre entre 1 et 1000\n");
                return false;
            }
        } else if (arg == "--warmup") {
            const char * v = valeur("--warmup");
            if (!v) { return false; }
            o.warmup = std::atoi(v);
            if (o.warmup < 0 || o.warmup > 1000) {
                std::fprintf(stderr, "--warmup doit etre entre 0 et 1000\n");
                return false;
            }
        } else if (arg == "--device") {
            const char * v = valeur("--device");
            if (!v) { return false; }
            o.device = std::atoi(v);
            if (o.device < 0) {
                std::fprintf(stderr, "--device doit etre positif\n");
                return false;
            }
        } else if (arg == "--allow-any-gpu") {
            o.allow_any_gpu = true;
        } else if (arg == "--json") {
            o.json = true;
        } else {
            std::fprintf(stderr, "option inconnue : %s\n", arg.c_str());
            afficher_aide(argv[0]);
            return false;
        }
    }
    return true;
}

enum class Sens { HtoD, DtoH, DtoD };

const char * nom_sens(Sens s) {
    switch (s) {
        case Sens::HtoD: return "HtoD";
        case Sens::DtoH: return "DtoH";
        case Sens::DtoD: return "DtoD";
    }
    return "?";
}

cudaMemcpyKind kind_sens(Sens s) {
    switch (s) {
        case Sens::HtoD: return cudaMemcpyHostToDevice;
        case Sens::DtoH: return cudaMemcpyDeviceToHost;
        case Sens::DtoD: return cudaMemcpyDeviceToDevice;
    }
    return cudaMemcpyDefault;
}

// Un groupe de transferts entre deux events, sur le flux 0.
double executer_groupe(Sens sens, size_t payload, int nb, void * hote, void * dev_a,
                       void * dev_b, cudaEvent_t debut, cudaEvent_t fin) {
    void * source = nullptr;
    void * destination = nullptr;
    switch (sens) {
        case Sens::HtoD: source = hote;  destination = dev_a; break;
        case Sens::DtoH: source = dev_b; destination = hote;  break;
        case Sens::DtoD: source = dev_a; destination = dev_b; break;
    }
    CUDA_VERIF(cudaEventRecord(debut, 0));
    for (int i = 0; i < nb; ++i) {
        CUDA_VERIF(cudaMemcpyAsync(destination, source, payload, kind_sens(sens), 0));
    }
    CUDA_VERIF(cudaEventRecord(fin, 0));
    CUDA_VERIF(cudaEventSynchronize(fin));
    float ms = 0.0f;
    CUDA_VERIF(cudaEventElapsedTime(&ms, debut, fin));
    return static_cast<double>(ms);
}

Statistiques resumer(const std::vector<double> & temps_ms, size_t octets_utiles) {
    Statistiques s;
    if (temps_ms.empty()) {
        return s;
    }
    s.mediane_ms = mediane(temps_ms);
    s.min_ms = *std::min_element(temps_ms.begin(), temps_ms.end());
    s.max_ms = *std::max_element(temps_ms.begin(), temps_ms.end());
    s.gbps_payload = gbps(octets_utiles, s.mediane_ms);
    s.gbps_lecture_ecriture = 2.0 * s.gbps_payload;
    return s;
}

// Verifie que chaque octet du payload revient intact (motif unique).
bool verifier_contenu(const unsigned char * octets, size_t taille, size_t & ecarts) {
    ecarts = 0;
    for (size_t i = 0; i < taille; ++i) {
        if (octets[i] != kMotif) {
            if (ecarts < 8) {
                std::fprintf(stderr, "  contenu inattendu a l'offset %zu : 0x%02X\n", i,
                             octets[i]);
            }
            ++ecarts;
        }
    }
    return ecarts == 0;
}

}  // namespace

int main(int argc, char ** argv) {
    Options options;
    if (!lire_options(argc, argv, options)) {
        return argc > 1 && (std::string(argv[1]) == "--help" || std::string(argv[1]) == "-h")
                   ? 0 : 2;
    }

    int compte = 0;
    CUDA_VERIF(cudaGetDeviceCount(&compte));
    if (compte <= 0) {
        std::fprintf(stderr, "aucun GPU CUDA visible\n");
        return 2;
    }
    if (options.device >= compte) {
        std::fprintf(stderr, "ordinal %d hors plage (%d GPU visible(s))\n", options.device,
                     compte);
        return 2;
    }
    CUDA_VERIF(cudaSetDevice(options.device));

    cudaDeviceProp prop{};
    CUDA_VERIF(cudaGetDeviceProperties(&prop, options.device));
    const std::string nom(prop.name);
    std::printf("GPU %d : %s (sm_%d%d, %d SM, %.0f MiB VRAM)\n", options.device, prop.name,
                prop.major, prop.minor, prop.multiProcessorCount,
                static_cast<double>(prop.totalGlobalMem) / kMio);
    if (options.device != 0) {
        std::fprintf(stderr, "ATTENTION : ordinal %d, la campagne attend l'ordinal 0\n",
                     options.device);
    }
    if (nom.find("4080") == std::string::npos && !options.allow_any_gpu) {
        std::fprintf(stderr,
                     "GPU %s n'est pas un RTX 4080 ; relancer avec --allow-any-gpu si c'est "
                     "voulu (les chiffres ne seront pas comparables a la campagne)\n",
                     prop.name);
        return 2;
    }

    // Plafonds : 2 buffers device (512 MiB max) + 1 buffer hote pinned (256 MiB max).
    size_t libre = 0;
    size_t total = 0;
    CUDA_VERIF(cudaMemGetInfo(&libre, &total));
    const size_t besoin_device = 2 * options.payload;
    if (libre < besoin_device + 512 * kMio) {
        std::fprintf(stderr, "VRAM libre insuffisante : %.0f MiB libres, %.0f MiB demandes\n",
                     static_cast<double>(libre) / kMio,
                     static_cast<double>(besoin_device) / kMio + 512.0);
        return 2;
    }

    void * hote = nullptr;
    void * dev_a = nullptr;
    void * dev_b = nullptr;
    cudaEvent_t ev_debut = nullptr;
    cudaEvent_t ev_fin = nullptr;
    bool ok = true;

    CUDA_VERIF(cudaHostAlloc(&hote, options.payload, cudaHostAllocDefault));
    CUDA_VERIF(cudaMalloc(&dev_a, options.payload));
    CUDA_VERIF(cudaMalloc(&dev_b, options.payload));
    CUDA_VERIF(cudaEventCreate(&ev_debut));
    CUDA_VERIF(cudaEventCreate(&ev_fin));

    std::memset(hote, kMotif, options.payload);
    CUDA_VERIF(cudaMemcpyAsync(dev_a, hote, options.payload, cudaMemcpyHostToDevice, 0));
    CUDA_VERIF(cudaMemcpyAsync(dev_b, dev_a, options.payload, cudaMemcpyDeviceToDevice, 0));
    CUDA_VERIF(cudaDeviceSynchronize());

    const size_t octets_groupe = static_cast<size_t>(options.transferts) * options.payload;
    std::printf("payload %.1f MiB, %d transferts groupes, %d repetitions, %d echauffements\n",
                static_cast<double>(options.payload) / kMio, options.transferts, options.reps,
                options.warmup);
    std::printf("memoire : 2 x %.1f MiB VRAM + %.1f MiB RAM pinned\n",
                static_cast<double>(options.payload) / kMio,
                static_cast<double>(options.payload) / kMio);

    const Sens sens[] = {Sens::HtoD, Sens::DtoD, Sens::DtoH};
    std::vector<double> temps[3];
    for (int s = 0; s < 3; ++s) {
        temps[s].reserve(static_cast<size_t>(options.reps));
    }

    for (int w = 0; w < options.warmup; ++w) {
        for (int s = 0; s < 3; ++s) {
            executer_groupe(sens[s], options.payload, options.transferts, hote, dev_a, dev_b,
                            ev_debut, ev_fin);
        }
    }

    for (int r = 0; r < options.reps; ++r) {
        for (int s = 0; s < 3; ++s) {
            temps[s].push_back(executer_groupe(sens[s], options.payload, options.transferts,
                                               hote, dev_a, dev_b, ev_debut, ev_fin));
        }
    }
    CUDA_VERIF(cudaGetLastError());

    size_t ecarts = 0;
    ok = verifier_contenu(static_cast<const unsigned char *>(hote), options.payload, ecarts);

    Statistiques stats[3];
    for (int s = 0; s < 3; ++s) {
        stats[s] = resumer(temps[s], octets_groupe);
    }

    std::printf("\n%-6s %-11s %-12s %-12s %-12s %-12s\n", "sens", "transferts",
                "octets/groupe", "mediane ms", "GB/s payload", "GB/s lec+ecr");
    for (int s = 0; s < 3; ++s) {
        std::printf("%-6s %-11d %-12.1f %-12.3f %-12.2f %-12.2f\n", nom_sens(sens[s]),
                    options.transferts, static_cast<double>(octets_groupe) / kMio,
                    stats[s].mediane_ms, stats[s].gbps_payload, stats[s].gbps_lecture_ecriture);
    }

    std::printf("\nmin/max par sens (ms) : ");
    for (int s = 0; s < 3; ++s) {
        std::printf("%s %.3f/%.3f%s", nom_sens(sens[s]), stats[s].min_ms, stats[s].max_ms,
                    s < 2 ? " | " : "\n");
    }
    std::printf("detail des repetitions (ms) :\n");
    for (int s = 0; s < 3; ++s) {
        std::printf("  %-5s", nom_sens(sens[s]));
        for (double ms : temps[s]) {
            std::printf(" %8.3f", ms);
        }
        std::printf("\n");
    }
    std::printf("contenu : %s (%zu octet(s) different(s) sur %.1f MiB)\n",
                ok ? "intact" : "ALTERE", ecarts,
                static_cast<double>(options.payload) / kMio);

    if (options.json) {
        std::printf("{\"gpu\":\"%s\",\"payload_mib\":%.1f,\"transferts\":%d,\"reps\":%d,"
                    "\"h2d_gbps\":%.3f,\"d2h_gbps\":%.3f,\"d2d_gbps\":%.3f,"
                    "\"h2d_lec_ecr_gbps\":%.3f,\"d2h_lec_ecr_gbps\":%.3f,"
                    "\"d2d_lec_ecr_gbps\":%.3f,\"contenu_ok\":%s}\n",
                    prop.name, static_cast<double>(options.payload) / kMio, options.transferts,
                    options.reps, stats[0].gbps_payload, stats[2].gbps_payload,
                    stats[1].gbps_payload, stats[0].gbps_lecture_ecriture,
                    stats[2].gbps_lecture_ecriture, stats[1].gbps_lecture_ecriture,
                    ok ? "true" : "false");
    }

    if (ev_fin) { cudaEventDestroy(ev_fin); }
    if (ev_debut) { cudaEventDestroy(ev_debut); }
    if (dev_b) { cudaFree(dev_b); }
    if (dev_a) { cudaFree(dev_a); }
    if (hote) { cudaFreeHost(hote); }

    return ok ? 0 : 3;
}
