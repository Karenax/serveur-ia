import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Timeline, type LigneTimeline } from "./Timeline";
import { construireEchelle, joursEntre, numeroSemaine, positionDate } from "../../lib/gantt/timeScale";

const lignes: LigneTimeline[] = [
  {
    cle: "lot",
    nom: "Lot cadrage",
    type: "groupe",
    niveau: 0,
    debut: "2027-01-04",
    fin: "2027-01-22",
    avancement: 0,
    enfants: 2,
    replie: false,
  },
  {
    cle: "atelier",
    nom: "Atelier besoins",
    type: "tache",
    niveau: 1,
    debut: "2027-01-04",
    fin: "2027-01-08",
    avancement: 100,
  },
  {
    cle: "jalon",
    nom: "Comité",
    type: "jalon",
    niveau: 1,
    debut: "2027-01-06",
    fin: "2027-01-06",
    avancement: 0,
  },
];

afterEach(cleanup);

describe("échelle de temps", () => {
  it("compte en jours civils et numérote les semaines civiles et relatives", () => {
    const echelle = construireEchelle({
      debut: "2027-01-04",
      fin: "2027-01-15",
      zoom: "jour",
      aujourdhui: "2027-01-06",
      joursChomes: new Set(["2027-01-06"]),
    });
    expect(echelle.debut).toBe("2026-12-28");
    expect(echelle.largeurJour).toBe(28);
    expect(echelle.jours.find((jour) => jour.date === "2027-01-06")?.ouvrable).toBe(false);
    expect(echelle.jours.find((jour) => jour.date === "2027-01-09")?.weekEnd).toBe(true);
    expect(echelle.jours.find((jour) => jour.date === "2027-01-05")?.ouvrable).toBe(true);
    const semaine = echelle.semaines.find((valeur) => valeur.debut === "2027-01-04");
    expect(semaine?.numero).toBe(1);
    expect(semaine?.relative).toBe(1);
    expect(echelle.mois.find((valeur) => valeur.cle === "2026-12")?.jours).toBe(4);
    expect(echelle.annees.map((valeur) => valeur.annee)).toEqual([2026, 2027]);
    expect(numeroSemaine("2027-01-04")).toBe(1);
    expect(joursEntre("2027-01-04", "2027-01-08")).toBe(4);
    expect(positionDate(echelle, "2027-01-04")).toBe(7 * 28);
  });

  it("garde la même position au changement de zoom", () => {
    const jour = construireEchelle({ debut: "2027-01-04", fin: "2027-01-15", zoom: "jour" });
    const mois = construireEchelle({ debut: "2027-01-04", fin: "2027-01-15", zoom: "mois" });
    expect(positionDate(jour, "2027-01-11") / jour.largeurJour).toBe(
      positionDate(mois, "2027-01-11") / mois.largeurJour,
    );
  });
});

describe("chronologie", () => {
  it("place une barre par tâche et un losange par jalon du même jour", () => {
    render(<Timeline lignes={lignes} debut="2027-01-04" fin="2027-01-22" zoom="jour" aujourdhui="2027-01-06" />);
    const barres = screen.getAllByLabelText(/du 04\/01|du 06\/01/);
    expect(barres).toHaveLength(3);
    const atelier = screen.getByLabelText("Atelier besoins, du 04/01 au 08/01, avancement 100 pour cent");
    expect(atelier.getAttribute("style")).toContain("width: 140px");
    const jalon = screen.getByLabelText("Comité, du 06/01 au 06/01, jalon");
    expect(jalon.getAttribute("style")).toContain("left: 252px");
    expect(screen.getByLabelText("Lot cadrage, du 04/01 au 22/01, groupe")).toBeTruthy();
    expect(document.querySelector(".gantt-timeline-jalon")).toBeTruthy();
  });

  it("remonte le défilement horizontal au parent", () => {
    const defilement = vi.fn();
    render(
      <Timeline
        lignes={lignes}
        debut="2027-01-04"
        fin="2027-01-22"
        zoom="jour"
        aujourdhui="2027-01-06"
        onDefilement={defilement}
      />,
    );
    const zone = document.querySelector(".gantt-timeline-scroll") as HTMLElement;
    zone.scrollLeft = 120;
    fireEvent.scroll(zone);
    expect(defilement).toHaveBeenCalledWith(120);
  });

  it("couvre la barre jusqu'à la fin affichée incluse, jours chômés compris", () => {
    // Régression 4.0.27 : tâche_3 du 0753, 20 jours ouvrés depuis le 03/12/2026.
    // La fin affichée est le 30/12 (calendrier), pas le 22/12 (durée en jours civils).
    const longue: LigneTimeline[] = [
      { cle: "t3", nom: "tâche_3", type: "tache", niveau: 0, debut: "2026-12-03", fin: "2026-12-30", avancement: 0 },
    ];
    render(<Timeline lignes={longue} debut="2026-11-26" fin="2026-12-30" zoom="jour" aujourdhui="2026-11-26" />);
    const barre = screen.getByLabelText("tâche_3, du 03/12 au 30/12, avancement 0 pour cent");
    expect(barre.getAttribute("title")).toBe("tâche_3 · 03/12 → 30/12 · 0 %");
    expect(barre.getAttribute("style")).toContain("width: 784px"); // 28 jours civils × 28 px
  });

  it("annonce les en-têtes de semaine civile et relative", () => {
    render(<Timeline lignes={lignes} debut="2027-01-04" fin="2027-01-08" zoom="semaine" aujourdhui="2027-01-05" />);
    expect(screen.getByTitle("Semaine 1 · semaine 1 du projet")).toBeTruthy();
    expect(screen.getByTitle("Semaine 53 · semaine 0 du projet")).toBeTruthy();
  });

  it("annonce les en-têtes de jour, les jours chômés et aujourd'hui", () => {
    render(
      <Timeline
        lignes={lignes}
        debut="2027-01-04"
        fin="2027-01-08"
        zoom="jour"
        aujourdhui="2027-01-05"
        joursChomes={new Set(["2027-01-07"])}
      />,
    );
    expect(screen.getByLabelText("07/01 férié")).toBeTruthy();
    expect(screen.getByLabelText("05/01")).toBeTruthy();
    expect(document.querySelector(".gantt-timeline-aujourdhui")).toBeTruthy();
  });

  it("transmet les gestes de déplacement et de redimensionnement", () => {
    const commencer = vi.fn();
    const bouger = vi.fn();
    const terminer = vi.fn();
    render(
      <Timeline
        lignes={lignes}
        debut="2027-01-04"
        fin="2027-01-22"
        zoom="jour"
        aujourdhui="2027-01-06"
        gestes={{
          projection: (ligne) => ({ debut: ligne.debut, fin: ligne.fin }),
          commencer,
          bouger,
          terminer,
          annuler: vi.fn(),
          enCours: null,
        }}
      />,
    );
    const barre = screen.getByLabelText("Atelier besoins, du 04/01 au 08/01, avancement 100 pour cent");
    fireEvent.pointerDown(barre, { clientX: 100 });
    expect(commencer).toHaveBeenCalledWith("atelier", "deplacer", 100);
    fireEvent.pointerMove(barre, { clientX: 156 });
    expect(bouger).toHaveBeenCalledWith(156);
    fireEvent.pointerUp(barre, { clientX: 156 });
    expect(terminer).toHaveBeenCalled();
    const poignee = screen.getByRole("separator", { name: "Allonger ou raccourcir Atelier besoins" });
    fireEvent.pointerDown(poignee, { clientX: 140 });
    expect(commencer).toHaveBeenLastCalledWith("atelier", "redimensionner", 140);
  });

  it("replie un groupe depuis la chronologie", () => {
    const basculer = vi.fn();
    render(
      <Timeline
        lignes={lignes}
        debut="2027-01-04"
        fin="2027-01-22"
        zoom="semaine"
        aujourdhui="2027-01-06"
        onBasculer={basculer}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Replier Lot cadrage" }));
    expect(basculer).toHaveBeenCalledWith("lot");
  });

  it("atténue les lignes hors trace", () => {
    render(
      <Timeline
        lignes={lignes}
        debut="2027-01-04"
        fin="2027-01-22"
        zoom="semaine"
        aujourdhui="2027-01-06"
        trace={new Set(["atelier"])}
      />,
    );
    const ligne = (cle: string) =>
      document.querySelector(`.gantt-timeline-ligne[data-cle="${cle}"]`) as HTMLElement;
    expect(ligne("atelier").className).not.toContain("is-cause-muted");
    expect(ligne("jalon").className).toContain("is-cause-muted");
    expect(ligne("lot").className).toContain("is-cause-muted");
  });
});
