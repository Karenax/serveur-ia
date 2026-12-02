(() => {
  const tauri = window.__TAURI_INTERNALS__;
  if (window.location.origin !== "__KIARA_GANTT_ORIGIN__" || typeof tauri?.invoke !== "function") return;
  const invoke = tauri.invoke.bind(tauri);
  Object.defineProperty(window, "__kiaraGanttFiles", {
    value: Object.freeze({
      invoke(command, args) {
        switch (command) {
          case "gantt_choisir_fichier":
            return invoke("gantt_choisir_fichier", {});
          case "gantt_enregistrer_fichier":
            return invoke("gantt_enregistrer_fichier", args);
          default:
            return Promise.reject(new Error("Commande de fichier indisponible."));
        }
      },
    }),
  });
})();
