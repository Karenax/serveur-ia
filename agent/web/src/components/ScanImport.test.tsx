import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ScanImport } from "../App";
import { api } from "../lib/api";

afterEach(()=>{delete document.body.dataset.kiaraWindows;cleanup();vi.restoreAllMocks();});
beforeEach(()=>{vi.spyOn(api,"projectImportRoots").mockResolvedValue({roots:[]});});
function selectFolder(name: string) {
  const file = new File(["budget"], "TDAO.xlsx");
  Object.defineProperty(file, 'webkitRelativePath', {value:`${name}/TDAO.xlsx`});
  fireEvent.change(screen.getByLabelText("Choisir le dossier réseau du projet"), {target:{files:[file]}});
}
function manual() {
  fireEvent.click(screen.getByRole("button",{name:"Création manuelle"}));
  fireEvent.change(screen.getByPlaceholderText("Code (ex : AIRB25LTH0806-A)"),{target:{value:"TEST-0807"}});
  fireEvent.change(screen.getByPlaceholderText("Titre du projet"),{target:{value:"Projet créé"}});
}
it("ouvre le dossier réseau par défaut lorsque le compte peut l’importer", () => {
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  expect(screen.getByRole("button",{name:"Depuis un dossier réseau"}).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("textbox",{name:"Chemin réseau (facultatif)"})).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Création manuelle"}));
  expect(screen.getByRole("button",{name:"Créer le projet"})).toBeTruthy();
  expect(screen.getByPlaceholderText("Code (ex : AIRB25LTH0806-A)")).toBeTruthy();
});
it("garde le formulaire manuel disponible quand le dossier réseau est indisponible", () => {
  render(<ScanImport reload={vi.fn()} close={vi.fn()} canImport={false}/>);
  expect(screen.getByRole("button",{name:"Créer le projet"})).toBeTruthy();
  expect(screen.queryByRole("textbox",{name:"Chemin réseau (facultatif)"})).toBeNull();
});
it("crée le projet depuis le formulaire soumis au clavier", async () => {
  const create=vi.spyOn(api,"createProject").mockResolvedValue({id:"created"});
  const onCreated=vi.fn().mockResolvedValue(undefined);
  render(<ScanImport reload={vi.fn()} close={vi.fn()} onCreated={onCreated}/>);
  manual();
  fireEvent.submit(screen.getByRole("button",{name:"Créer le projet"}).closest("form")!);
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith("created"));
  expect(create).toHaveBeenCalledWith("TEST-0807","Projet créé");
});
it("attend le rafraîchissement du portefeuille avant de fermer et bloque les doublons", async () => {
  let release!:()=>void;
  const reload=vi.fn(()=>new Promise<void>(resolve=>{release=resolve;}));
  const close=vi.fn();
  const create=vi.spyOn(api,"createProject").mockResolvedValue({id:"created"});
  render(<ScanImport reload={reload} close={close}/>);manual();
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await waitFor(()=>expect(reload).toHaveBeenCalledOnce());
  fireEvent.click(screen.getByRole("button",{name:"Création…"}));
  expect(create).toHaveBeenCalledOnce();expect(close).not.toHaveBeenCalled();
  release();await waitFor(()=>expect(close).toHaveBeenCalledOnce());
});
it("affiche l’échec de création sans perdre les champs ni quitter le formulaire", async () => {
  vi.spyOn(api,"createProject").mockRejectedValue(new Error("Création indisponible"));
  const close=vi.fn(),reload=vi.fn();
  render(<ScanImport reload={reload} close={close}/>);manual();
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await screen.findByText("Création indisponible");
  expect((screen.getByPlaceholderText("Titre du projet") as HTMLInputElement).value).toBe("Projet créé");
  expect(close).not.toHaveBeenCalled();expect(reload).not.toHaveBeenCalled();
});
it("crée le projet depuis la sélection du portail avant d’envoyer les classeurs", async () => {
  const create=vi.spyOn(api,"createProject").mockResolvedValue({id:"created"});
  const analyze=vi.spyOn(api,"applyProjectFolderAnalysis").mockResolvedValue({links:[],warnings:[]});
  const onCreated=vi.fn().mockResolvedValue(undefined);
  render(<ScanImport reload={vi.fn()} close={vi.fn()} onCreated={onCreated}/>);
  selectFolder("Projet importé");
  expect(analyze).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await screen.findByText("Analyse terminée. Aucun nouveau lien à enregistrer.");
  expect(create).toHaveBeenCalledWith("","",{folder_name:"Projet importé",folder_reference:""});
  expect(analyze).toHaveBeenCalledWith("created",expect.any(FormData));
  expect(create.mock.invocationCallOrder[0]).toBeLessThan(analyze.mock.invocationCallOrder[0]);
  expect((analyze.mock.calls[0][1].get("tdao") as File).name).toBe("TDAO.xlsx");
  fireEvent.click(screen.getByRole("button",{name:"Ouvrir le projet"}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith("created"));
});

it("ouvre le sélecteur Windows et attend la création avant de scanner le partage", async () => {
  document.body.dataset.kiaraWindows = 'true';
  const name = "AIRB26LTI3272-A - Calcul";
  const path = "V:\\Affaires\\"+name;
  const chooser=vi.spyOn(api,"projectFolderDialog").mockImplementation(async action=>
    action === 'choose' ? {folder:null,choosing:true} : {folder:path,choosing:false});
  const validate=vi.spyOn(api,"validateProjectFolder").mockResolvedValue({folder:path});
  let finish!: (value:{id:string})=>void;
  const create=vi.spyOn(api,"createProject").mockImplementation(()=>new Promise(resolve=>{finish=resolve;}));
  const analyze=vi.spyOn(api,"startProjectFolderAnalysis").mockResolvedValue({status:"pending"});
  vi.spyOn(api,"projectFolderAnalysisStatus").mockResolvedValue({status:"done",links:["dernier_tdao","dernier_tdsp"]});
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  expect(screen.queryByLabelText("Choisir le dossier réseau du projet")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"Choisir un dossier réseau"}));
  await screen.findByDisplayValue(path);
  expect(chooser).toHaveBeenCalledWith("choose");
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await waitFor(()=>expect(create).toHaveBeenCalledWith("","",{folder_name:name,folder_reference:path}));
  expect(validate).toHaveBeenCalledWith(path);
  expect(analyze).not.toHaveBeenCalled();
  finish({id:"nouveau"});
  await screen.findByText("Liens enregistrés · TDAO, TDSP");
  expect(analyze).toHaveBeenCalledWith("nouveau",path);
});

it("garde le projet créé et relance une analyse en échec sans le créer deux fois", async () => {
  document.body.dataset.kiaraWindows = 'true';
  const path="V:\\Affaires\\AIRB26LTI3272-A";
  vi.spyOn(api,"validateProjectFolder").mockResolvedValue({folder:path});
  const create=vi.spyOn(api,"createProject").mockResolvedValue({id:"created"});
  const analyze=vi.spyOn(api,"startProjectFolderAnalysis")
    .mockRejectedValueOnce(new Error("Le poste est momentanément indisponible"))
    .mockResolvedValueOnce({status:"done",links:["dernier_tdao"]});
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  fireEvent.change(screen.getByLabelText("Dossier réseau du projet"),{target:{value:path}});
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await screen.findByText("Le poste est momentanément indisponible");
  expect(screen.getByRole("button",{name:"Ouvrir le projet"})).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Relancer l’analyse"}));
  await screen.findByText("Liens enregistrés · TDAO");
  expect(create).toHaveBeenCalledOnce();
  expect(analyze).toHaveBeenCalledTimes(2);
});

it("explique un dossier inaccessible avant de créer le projet", async () => {
  document.body.dataset.kiaraWindows = 'true';
  vi.spyOn(api,"validateProjectFolder").mockRejectedValue(new Error("Ce dossier est inaccessible depuis votre poste."));
  const create=vi.spyOn(api,"createProject").mockResolvedValue({id:"created"});
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  fireEvent.change(screen.getByLabelText("Dossier réseau du projet"),{target:{value:"V:\\Absent"}});
  fireEvent.click(screen.getByRole("button",{name:"Créer le projet"}));
  await screen.findByText("Ce dossier est inaccessible depuis votre poste.");
  expect(create).not.toHaveBeenCalled();
});

it("montre les dossiers de départ configurés et prépare le chemin choisi", async () => {
  document.body.dataset.kiaraWindows = 'true';
  vi.mocked(api.projectImportRoots).mockResolvedValue({roots:["V:\\Affaires","V:\\Clients"]});
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  fireEvent.click(await screen.findByText("Dossiers de départ autorisés"));
  fireEvent.click(screen.getByRole("button",{name:"Utiliser V:\\Affaires"}));
  const folder = screen.getByLabelText("Dossier réseau du projet") as HTMLInputElement;
  expect(folder.value).toBe("V:\\Affaires");
  expect(document.activeElement).toBe(folder);
});
