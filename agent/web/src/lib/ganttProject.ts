export type GanttSchedule = {
  start_date: string;
  planned_end_date: string;
  milestones: {title: string; forecast_date: string}[];
};

const day = 86_400_000;
const weekdays = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const defaultWeek = ["1", "0", "0", "0", "0", "0", "1"];
const iso = (time: number) => new Date(time).toISOString().slice(0, 10);

function parseDate(value: string) {
  const time = Date.parse(`${value}T00:00:00Z`);
  if (!/^(?!0000)\d{4}-\d{2}-\d{2}$/.test(value) || !Number.isFinite(time) || iso(time) !== value) {
    throw new Error("Le planning contient une date invalide.");
  }
  return time;
}

function workingCalendar(project: Element) {
  const week = project.querySelector("calendars default-week");
  const weekendsOnlyDisplayed = project.querySelector("calendars only-show-weekends")?.getAttribute("value") === "true";
  const weekends = weekdays.map((name, index) => (week?.getAttribute(name) ?? defaultWeek[index]) === "1");
  const holidays = new Map<string, string>();
  for (const entry of project.querySelectorAll("calendars > date")) {
    const year = entry.getAttribute("year") || "";
    const month = (entry.getAttribute("month") || "").padStart(2, "0");
    const date = (entry.getAttribute("date") || "").padStart(2, "0");
    parseDate(`${year ? year.padStart(4, "0") : "2000"}-${month}-${date}`);
    holidays.set(`${year ? year.padStart(4, "0") + "-" : ""}${month}-${date}`, entry.getAttribute("type") || "HOLIDAY");
  }
  return (time: number) => {
    const date = iso(time);
    const event = holidays.get(date);
    if (event === "WORKING_DAY") return true;
    if (event === "HOLIDAY" || (!event && holidays.get(date.slice(5)) === "HOLIDAY")) return false;
    return weekendsOnlyDisplayed || !weekends[new Date(time).getUTCDay()];
  };
}

export function parseGanttProject(xml: string): GanttSchedule {
  if (/<!DOCTYPE\b/i.test(xml)) throw new Error("Ce fichier utilise une déclaration XML incompatible.");
  const document = new DOMParser().parseFromString(xml, "application/xml");
  const project = document.documentElement;
  const tasks = project.querySelector(":scope > tasks");
  if (project.tagName !== "project" || document.querySelector("parsererror") || !tasks) {
    throw new Error("Choisissez un fichier .gan enregistré par GanttProject.");
  }

  const isWorking = workingCalendar(project);
  const milestones: GanttSchedule["milestones"] = [];
  let earliest = Infinity;
  let latest = -Infinity;
  let calendarSteps = 0;
  for (const task of tasks.querySelectorAll("task")) {
    const startDate = task.getAttribute("start") || "";
    const start = parseDate(startDate);
    const isMilestone = task.getAttribute("meeting") === "true";
    if (isMilestone) {
      const title = (task.getAttribute("name") || "").trim();
      if (!title || title.length > 255) throw new Error("Le planning contient un intitulé de jalon invalide.");
      milestones.push({title, forecast_date: startDate});
      if (milestones.length > 1000) throw new Error("Ce planning dépasse la limite de 1 000 jalons par import.");
    } else if (task.querySelector(":scope > task")) {
      // Summary tasks derive their dates from their children.
      continue;
    }

    const duration = isMilestone ? "0" : task.getAttribute("duration") || "";
    if (!/^\d{1,5}$/.test(duration)) throw new Error("Le planning contient une durée de tâche invalide.");
    let end = start;
    for (let remaining = Number(duration); remaining > 0; end += day) {
      if (++calendarSteps > 1_000_000 || end > Date.UTC(9999, 11, 31)) {
        throw new Error("La fin du planning ne peut pas être calculée. Vérifiez les durées et le calendrier dans GanttProject.");
      }
      if (isWorking(end) && --remaining === 0) break;
    }
    earliest = Math.min(earliest, start);
    latest = Math.max(latest, end);
  }
  if (!Number.isFinite(earliest)) throw new Error("Ce fichier ne contient aucune tâche planifiée.");
  return {start_date: iso(earliest), planned_end_date: iso(latest), milestones};
}
