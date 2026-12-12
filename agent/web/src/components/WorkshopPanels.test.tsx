import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../lib/api";
import { BomPanel } from "./WorkshopPanels";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("conserve la quantité en cas d’échec et confirme l’état après l’enregistrement", async () => {
  const line={id:"l1",reference:"S",designation:"Support",quantity:2,supplier:"",status:"todo"};
  vi.spyOn(api, "bom").mockImplementation(async()=>({count:1,lines:[{...line}]}));
  const saved=async (_project:string,_id:string,change:object)=>{Object.assign(line,change);return {id:line.id};};
  const patch = vi.spyOn(api, "patchBomLine")
    .mockRejectedValueOnce(new Error("Indisponible")).mockImplementationOnce(saved)
    .mockRejectedValueOnce(new Error("Indisponible")).mockImplementationOnce(saved);
  render(<BomPanel projectId="p1"/>);
  const input = await screen.findByRole("spinbutton",{name:"Quantité de Support"}) as HTMLInputElement;
  fireEvent.change(input,{target:{value:"5.5"}});
  fireEvent.blur(input);
  expect((await screen.findByRole("alert")).textContent).toBe("Quantité non enregistrée.");
  expect(input.value).toBe("5.5");
  const retry=screen.getByRole("button",{name:"Réessayer d’enregistrer la quantité de Support"});
  retry.focus();fireEvent.click(retry);
  await waitFor(()=>expect(screen.queryByRole("alert")).toBeNull());
  expect(input.value).toBe("5.5");
  expect(document.activeElement).toBe(input);
  const status = screen.getByRole("combobox",{name:"État de Support"}) as HTMLSelectElement;
  fireEvent.change(status,{target:{value:"done"}});
  expect((await screen.findByRole("alert")).textContent).toContain("État non enregistré");
  expect(status.value).toBe("todo");
  fireEvent.change(status,{target:{value:"done"}});
  await waitFor(()=>expect(status.value).toBe("done"));
  expect(patch.mock.calls.map(call=>call[2])).toEqual([{quantity:5.5},{quantity:5.5},{status:"done"},{status:"done"}]);
});

it("garde la ligne à ajouter en cas d’échec", async () => {
  vi.spyOn(api,"bom").mockResolvedValue({count:0,lines:[]});
  const add=vi.spyOn(api,"addBomLine").mockRejectedValueOnce(new Error("Indisponible")).mockResolvedValue({id:"l1"});
  render(<BomPanel projectId="p1"/>);
  const name=await screen.findByRole("textbox",{name:"Désignation"}) as HTMLInputElement;
  fireEvent.change(name,{target:{value:"Support"}});
  fireEvent.click(screen.getByRole("button",{name:"Ajouter la ligne"}));
  await screen.findByRole("alert");
  expect(name.value).toBe("Support");
  fireEvent.click(screen.getByRole("button",{name:"Ajouter la ligne"}));
  await waitFor(()=>expect(name.value).toBe(""));
  expect(add).toHaveBeenCalledTimes(2);
});

it("ouvre le sélecteur depuis le bouton et garde les lignes visibles si l'import échoue", async () => {
  const load = vi.spyOn(api, "bom").mockResolvedValue({count:1, lines:[
    {id:"bom1", reference:"REF", designation:"Tôle", quantity:2, supplier:"Atelier", status:"todo"},
  ]});
  const upload = vi.spyOn(api, "importBomCsv")
    .mockRejectedValueOnce(new Error("Quantité invalide à la ligne 3"))
    .mockResolvedValueOnce({created:1});
  render(<BomPanel projectId="project-id" />);

  const button = await screen.findByRole("button", {name:"Importer un CSV"});
  const input = screen.getByLabelText("Fichier de nomenclature CSV") as HTMLInputElement;
  const picker = vi.spyOn(input, "click").mockImplementation(() => {});
  button.focus();
  expect(document.activeElement).toBe(button);
  fireEvent.click(button);
  expect(picker).toHaveBeenCalledOnce();

  const file = new File(["Référence;Désignation\nREF;Tôle"], "atelier.csv", {type:"text/csv"});
  fireEvent.change(input, {target:{files:[file]}});
  expect((await screen.findByRole("alert")).textContent).toBe("Quantité invalide à la ligne 3");
  expect(screen.getByText("Tôle")).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(1);

  fireEvent.change(input, {target:{files:[file]}});
  await screen.findByText("1 ligne importée.");
  expect(upload.mock.calls).toEqual([["project-id",file], ["project-id",file]]);
  expect(load).toHaveBeenCalledTimes(2);
});
