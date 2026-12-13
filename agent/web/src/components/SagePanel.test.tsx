import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../lib/api";
import * as http from "../lib/http";
import { HttpError } from "../lib/httpError";
import { SagePanel } from "./SagePanel";

function exportFile(path: string, lastModified: number, content = "Affaire;Fournisseur\nA-100;Fictif\n") {
  const name = path.split("/").pop()!;
  const file = new File([content], name, { lastModified, type: "text/csv" });
  Object.defineProperty(file, "webkitRelativePath", { value: path });
  return file;
}

const emptyStatus = { batch: null, sources: [] };

beforeEach(() => {
  vi.spyOn(api, "sageStatus").mockResolvedValue(emptyStatus);
  vi.spyOn(api, "sageConfig").mockResolvedValue({ root_path: "H:\\XPL\\XPL" });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("SagePanel", () => {
  it("n’offre pas la promotion du lot à un compte sans autorisation", async () => {
    vi.spyOn(api, "sageStatus").mockResolvedValue({...emptyStatus, can_import: false});
    const { container } = render(<SagePanel />);
    await screen.findByText(/administrateur du portefeuille peut importer/i);
    expect(screen.queryByRole("button", { name: "Lancer l’import" })).toBeNull();
    expect(container.querySelector('input[type="file"]')).toBeNull();
  });

  it("retient uniquement les CSV les plus récents directement dans Achats et Pointages", async () => {
    const run = vi.spyOn(api, "sageRun").mockResolvedValue({ id: "lot", status: "success", total_rows: 4, sources: [] });
    const { container } = render(<SagePanel />);
    await screen.findByText("H:\\XPL\\XPL");
    const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    expect((input as HTMLInputElement & { webkitdirectory?: boolean }).webkitdirectory).toBe(true);
    const launch = screen.getByRole("button", { name: "Lancer l’import" }) as HTMLButtonElement;
    expect(launch.disabled).toBe(true);

    fireEvent.change(input, { target: { files: [
      exportFile("Exports/Achats/archive.csv", 100),
      exportFile("Exports/Achats/achats.CSV", 200),
      exportFile("Exports/Achats/notes.txt", 300),
      exportFile("Exports/Achats/sous-dossier/tres-recent.csv", 900),
      exportFile("Exports/Pointages/ancien.csv", 50),
      exportFile("Exports/Pointages/pointages.csv", 150),
      exportFile("Exports/Pointages/sous-dossier/recent.csv", 900),
      exportFile("Exports/Ventes/ventes.csv", 900),
    ] } });

    expect(screen.getByText("achats.CSV")).toBeTruthy();
    expect(screen.getByText("pointages.csv")).toBeTruthy();
    expect(screen.queryByText("archive.csv")).toBeNull();
    expect(screen.queryByText("tres-recent.csv")).toBeNull();
    expect(screen.queryByText("ventes.csv")).toBeNull();
    expect(run).not.toHaveBeenCalled();
    expect((screen.getByRole("button", { name: "Lancer l’import" }) as HTMLButtonElement).disabled).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Lancer l’import" }));
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
    expect(run.mock.calls[0][0].name).toBe("achats.CSV");
    expect(run.mock.calls[0][1].name).toBe("pointages.csv");
    await screen.findByText(/Import terminé\. 4 lignes/);
  });

  it("explique un accès refusé et permet de réessayer après erreur", async () => {
    const run = vi.spyOn(api, "sageRun")
      .mockRejectedValueOnce(new HttpError(403, "forbidden"))
      .mockResolvedValueOnce({ id: "lot", status: "success", total_rows: 2, sources: [] });
    const { container } = render(<SagePanel />);
    const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    fireEvent.change(input, { target: { files: [
      exportFile("Exports/Achats/achats.csv", 100),
      exportFile("Exports/Pointages/pointages.csv", 100),
    ] } });

    fireEvent.click(screen.getByRole("button", { name: "Lancer l’import" }));
    expect(await screen.findByText(/administrateur du portefeuille peut lancer/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Réessayer l’import" }));
    await screen.findByText(/Import terminé\. 2 lignes/);
    expect(run).toHaveBeenCalledTimes(2);
  });

  it("transporte seulement les deux fichiers sous les champs achats et pointages", async () => {
    const read = vi.spyOn(http, "request").mockResolvedValue({ id: "lot", status: "success", total_rows: 1, sources: [] });
    const achats = exportFile("Exports/Achats/achats.csv", 100);
    const pointages = exportFile("Exports/Pointages/pointages.csv", 100);

    await api.sageRun(achats, pointages);

    expect(read).toHaveBeenCalledTimes(1);
    const [url, init] = read.mock.calls[0];
    expect(url).toBe("/api/v1/sage/run");
    expect(init?.method).toBe("POST");
    const body = init?.body as FormData;
    expect(body.get("achats")).toBeInstanceOf(File);
    expect(body.get("pointages")).toBeInstanceOf(File);
    expect((body.get("achats") as File).name).toBe("achats.csv");
    expect((body.get("pointages") as File).name).toBe("pointages.csv");
    expect(Array.from(body.keys())).toEqual(["achats", "pointages"]);
  });

  it("montre les volumes et applique le remplacement vide uniquement après confirmation", async () => {
    const preview = new HttpError(409, "Confirmer", {confirmation: "fichiers-validés", sources: [
      {source:"achats", folder:"Achats", previous_rows:6, rows:0},
      {source:"pointages", folder:"Pointages", previous_rows:4, rows:5},
    ]});
    const run = vi.spyOn(api, "sageRun").mockRejectedValueOnce(preview).mockRejectedValueOnce(preview)
      .mockResolvedValueOnce({id:"lot",status:"success",total_rows:5,sources:[]});
    const {container} = render(<SagePanel/>);
    const achats = exportFile("Exports/Achats/achats.csv", 100, "Affaire\n");
    const pointages = exportFile("Exports/Pointages/pointages.csv", 100);
    fireEvent.change(container.querySelector<HTMLInputElement>('input[type="file"]')!, {target:{files:[achats, pointages]}});
    fireEvent.click(screen.getByRole("button", {name:"Lancer l’import"}));
    await screen.findByText("Achats · 6 → 0 lignes");
    expect(screen.getByText("Pointages · 4 → 5 lignes")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", {name:"Annuler"}));
    expect(run).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", {name:"Lancer l’import"}));
    fireEvent.click(await screen.findByRole("button", {name:"Confirmer le remplacement"}));
    await waitFor(() => expect(run).toHaveBeenLastCalledWith(achats, pointages, "fichiers-validés"));
  });
});
