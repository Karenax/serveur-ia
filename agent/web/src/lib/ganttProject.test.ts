import { expect, it } from "vitest";
import { parseGanttProject } from "./ganttProject";

it("calcule la fin ouvrée et lit les jalons imbriqués sans utiliser les dates d’affichage ou de référence", () => {
  const schedule = parseGanttProject(`<project view-date="2026-09-01">
    <calendars><day-types><default-week sat="1" sun="1"/></day-types>
      <date year="2026" month="12" date="25"/>
      <date year="" month="12" date="28" type="HOLIDAY"/>
      <date year="2026" month="12" date="26" type="WORKING_DAY"/>
    </calendars>
    <tasks><task name="Groupe" start="2026-11-01" duration="90">
      <task name="Études" start="2026-12-24" duration="3"/>
      <task name="Revue &amp; livraison" start="2026-12-27" meeting="true" duration="1"/>
    </task></tasks>
    <baseline><task start="2027-01-01" duration="20"/></baseline>
  </project>`);
  expect(schedule).toEqual({
    start_date: "2026-12-24",
    planned_end_date: "2026-12-29",
    milestones: [{title: "Revue & livraison", forecast_date: "2026-12-27"}],
  });
});

it("respecte les week-ends travaillés et inclut le dernier jalon dans les dates du projet", () => {
  expect(parseGanttProject(`<project><calendars><day-types><calendar>
    <only-show-weekends value="true"/>
    </calendar></day-types></calendars>
    <tasks><task start="2026-11-27" duration="2"/>
    <task name="FAT" start="2026-11-28" meeting="true" duration="0"/></tasks></project>`))
    .toMatchObject({start_date: "2026-11-27", planned_end_date: "2026-11-28"});
  expect(parseGanttProject(`<project><tasks><task start="2026-11-27" duration="1"/>
    <task name="Livraison" start="2026-12-01" meeting="true" duration="0"/></tasks></project>`)
    .planned_end_date).toBe("2026-12-01");
});

it.each([
  "<project><tasks>",
  "<document><tasks/></document>",
  "<project><tasks/></project>",
  '<project><tasks><task start="2026-02-30" duration="5"/></tasks></project>',
  '<project><tasks><task start="2026-11-27" duration="-1"/></tasks></project>',
  '<!DOCTYPE project><project><tasks/></project>',
])("refuse un planning invalide (%s)", xml => {
  expect(() => parseGanttProject(xml)).toThrow();
});
