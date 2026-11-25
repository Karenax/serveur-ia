import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CalendarImport } from "./CalendarImport";

const ics = (...evenements: string[]) =>
  `BEGIN:VCALENDAR\r\nVERSION:2.0\r\n${evenements.join("")}END:VCALENDAR\r\n`;

const simple = (uid: string, debut: string) =>
  `BEGIN:VEVENT\r\nUID:${uid}\r\nSUMMARY:Férié ${uid}\r\nDTSTART;VALUE=DATE:${debut}\r\nEND:VEVENT\r\n`;

const recurring = (uid: string, debut: string, count: number) =>
  `BEGIN:VEVENT\r\nUID:${uid}\r\nSUMMARY:Récurrent\r\nDTSTART;VALUE=DATE:${debut}\r\n` +
  `RRULE:FREQ=WEEKLY;COUNT=${count}\r\nEND:VEVENT\r\n`;

const rendre = (options: Partial<Parameters<typeof CalendarImport>[0]> = {}) =>
  render(<CalendarImport onRetenir={vi.fn()} onFermer={vi.fn()} {...options} />);

afterEach(cleanup);

describe("import iCalendar", () => {
  it("lit un événement simple et ses jours", () => {
    const retenir = vi.fn();
    rendre({ onRetenir: retenir });
    fireEvent.change(screen.getByLabelText("Contenu .ics"), { target: { value: ics(simple("e1", "20270215")) } });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByText(/1 événement\(s\), 1 jour\(s\) concerné\(s\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retenir ces jours" }));
    expect(retenir).toHaveBeenCalledWith(
      ["2027-02-15"],
      "1 jour(s) iCalendar prêts à devenir des jours fériés.",
    );
  });

  it("développe une récurrence hebdomadaire", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Contenu .ics"), {
      target: { value: ics(recurring("e1", "20270215", 3)) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByText(/3 jour\(s\) concerné\(s\)/)).toBeTruthy();
  });

  it("signale un doublon selon la politique choisie", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Contenu .ics"), {
      target: { value: ics(simple("e1", "20270215"), simple("e1", "20270216")) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByRole("alert").textContent).toBe("e1 : doublon dans le fichier");

    fireEvent.change(screen.getByLabelText("Politique de doublon"), { target: { value: "remplacer" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByText(/1 événement\(s\)/)).toBeTruthy();
  });

  it("refuse un contenu sans en-tête", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Contenu .ics"), { target: { value: "n'importe quoi" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByRole("alert").textContent).toBe("Contenu sans BEGIN:VCALENDAR.");
  });

  it("signale les jours déjà fériés", () => {
    rendre({ joursExistants: ["2027-02-15"] });
    fireEvent.change(screen.getByLabelText("Contenu .ics"), {
      target: { value: ics(simple("e1", "20270215")) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByText(/dont 1 déjà férié\(s\)/)).toBeTruthy();
  });

  it("reste consultable sans droits d'écriture", () => {
    rendre({ canEdit: false });
    expect((screen.getByLabelText("Contenu .ics") as HTMLTextAreaElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Analyser" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
