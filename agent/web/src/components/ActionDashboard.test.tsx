import {afterEach, expect, it, vi} from "vitest";
import {cleanup, fireEvent, render, screen} from "@testing-library/react";
import {api} from "../lib/api";
import {ActionDashboard} from "./ActionDashboard";

afterEach(()=>{cleanup();vi.restoreAllMocks();});

it("retire les propositions ordinaires des priorités mais conserve la validation des dates", async()=>{
  const base={project_id:"p1",project_code:"REC",kind:"knowledge",count:1,due_date:""};
  vi.spyOn(api,"actions").mockResolvedValue({actions:[
    {...base, tab:"connaissance",title:"Décisions de connaissance attendues"},
    {...base, tab:"milestones",title:"Dates de jalons à valider"},
    {...base, kind:"cdc_review",tab:"cdc",title:"Exigences CDC à confirmer"},
  ],pending_mails:0,total:3,horizon_days:14});
  const open=vi.fn();
  render(<ActionDashboard onOpen={open}/>);
  fireEvent.click(await screen.findByRole("button",{name:"Ouvrir Dates de jalons à valider · REC"}));
  expect(open).toHaveBeenCalledWith("p1","milestones",undefined);
  expect(screen.getByRole("button",{name:"Ouvrir Exigences CDC à confirmer · REC"})).toBeTruthy();
  expect(screen.queryByText("Décisions de connaissance attendues")).toBeNull();
});
