import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ScanImport } from "../App";
import { api } from "../lib/api";

afterEach(()=>{cleanup();vi.restoreAllMocks();});
function manual() {
  fireEvent.click(screen.getByRole("button",{name:"Création manuelle"}));
  fireEvent.change(screen.getByPlaceholderText("Code (ex : AIRB25LTH0806-A)"),{target:{value:"TEST-0807"}});
  fireEvent.change(screen.getByPlaceholderText("Titre du projet"),{target:{value:"Projet créé"}});
}
it("s’ouvre sur la création manuelle dans un formulaire utilisable au clavier", () => {
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  const manualButton=screen.getByRole("button",{name:"Création manuelle"});
  expect(manualButton.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button",{name:"Depuis un dossier réseau"}).getAttribute("aria-pressed")).toBe("false");
  expect(screen.getByRole("button",{name:"Créer le projet"})).toBeTruthy();
  expect(screen.getByPlaceholderText("Code (ex : AIRB25LTH0806-A)")).toBeTruthy();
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
it("notifie le nouveau parcours après import d’un dossier réseau", async () => {
  vi.spyOn(api,"scanFolder").mockResolvedValue({code:"TEST-0808",title:"Projet importé"});
  vi.spyOn(api,"importFolder").mockResolvedValue({id:"imported"});
  const onCreated=vi.fn().mockResolvedValue(undefined),reload=vi.fn(),close=vi.fn();
  render(<ScanImport reload={reload} close={close} onCreated={onCreated}/>);
  fireEvent.click(screen.getByRole("button",{name:"Depuis un dossier réseau"}));
  fireEvent.change(screen.getByPlaceholderText(/Chemin réseau/),{target:{value:"C:/fixtures/project"}});
  fireEvent.click(screen.getByRole("button",{name:/Scanner/}));
  fireEvent.click(await screen.findByRole("button",{name:"Importer le projet"}));
  await waitFor(()=>expect(onCreated).toHaveBeenCalledWith("imported"));
  expect(reload).not.toHaveBeenCalled();expect(close).not.toHaveBeenCalled();
});

it("affiche un ancien document contradictoire sans remplacer le code du dossier",async()=>{
  vi.spyOn(api,"scanFolder").mockResolvedValue({code:"AIRB26LTH0205-A",title:"LED 2026",budget_h:0,
    warnings:["TDAO : code AIRB23LTH3146-A différent du dossier AIRB26LTH0205-A."]});
  const importer=vi.spyOn(api,"importFolder").mockResolvedValue({id:"new-project"});
  render(<ScanImport reload={vi.fn()} close={vi.fn()}/>);
  fireEvent.click(screen.getByRole("button",{name:"Depuis un dossier réseau"}));
  fireEvent.change(screen.getByPlaceholderText(/Chemin réseau/),{target:{value:"V:/06 - AIRBUS LT/AIRB26LTH0205-A - LED 2026"}});
  fireEvent.click(screen.getByRole("button",{name:/Scanner/}));
  await screen.findByRole("alert");
  expect((screen.getByRole("textbox",{name:/^Code$/}) as HTMLInputElement).value).toBe("AIRB26LTH0205-A");
  fireEvent.click(screen.getByRole("button",{name:"Importer le projet"}));
  await waitFor(()=>expect(importer).toHaveBeenCalledWith("V:/06 - AIRBUS LT/AIRB26LTH0205-A - LED 2026","AIRB26LTH0205-A","LED 2026"));
});
