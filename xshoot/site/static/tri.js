/* Tri du tableau d'accueil (Nom / Abonnés / Anomalies) et clic sur une ligne pour ouvrir la
   fiche. Amélioration seulement : sans JavaScript, le tableau reste lisible dans l'ordre
   initial (anomalies décroissantes) et le nom de chaque candidat est un lien. */
(function () {
  "use strict";
  var tableau = document.getElementById("candidats");
  var barre = document.querySelector(".tri");
  if (!tableau || !barre) { return; }
  var corps = tableau.tBodies[0];

  function nom(ligne) { return ligne.getAttribute("data-nom") || ""; }
  function parNom(a, b) {
    return nom(a).localeCompare(nom(b), "fr", { sensitivity: "base" });
  }
  function abonnes(ligne) {
    var n = Number(ligne.getAttribute("data-abonnes"));
    return isNaN(n) ? -1 : n;
  }
  function anomalie(ligne) {
    return (ligne.getAttribute("data-anomalie") || "0,0,-1").split(",").map(Number);
  }
  var comparateurs = {
    nom: parNom,
    abonnes: function (a, b) { return (abonnes(b) - abonnes(a)) || parNom(a, b); },
    anomalie: function (a, b) {
      var x = anomalie(a), y = anomalie(b);
      for (var i = 0; i < 3; i += 1) {
        if (x[i] !== y[i]) { return y[i] - x[i]; }
      }
      return parNom(a, b);
    }
  };

  var boutons = barre.querySelectorAll("button[data-tri]");
  function trier(cle) {
    var lignes = Array.prototype.slice.call(corps.rows);
    lignes.sort(comparateurs[cle]);
    lignes.forEach(function (ligne) { corps.appendChild(ligne); });
    Array.prototype.forEach.call(boutons, function (b) {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-tri") === cle));
    });
  }
  Array.prototype.forEach.call(boutons, function (b) {
    b.addEventListener("click", function () { trier(b.getAttribute("data-tri")); });
  });
  barre.hidden = false;

  Array.prototype.forEach.call(document.querySelectorAll("table.comparatif tbody tr"),
    function (ligne) {
      var lien = ligne.querySelector("a.lien-ligne");
      if (!lien) { return; }
      ligne.classList.add("cliquable");
      ligne.addEventListener("click", function (e) {
        if (e.target.closest("a") || window.getSelection().toString()) { return; }
        window.location.href = lien.href;
      });
    });
})();
