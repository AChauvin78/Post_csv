"""Couleurs, types de trait et légende des graphes."""

from collections.abc import Iterable

from .configurations import PAR_CAPTEUR, PAR_FICHIER, Graphe
from .courbes import Aspect, Courbe
from .donnees import TEMPS
from .legende import Entree
from .style import ENCRE, ROUGE, SANS, SYMBOLES, TRAITS, TRAITS_NOMMES, couleur, gris, nuance
from .vues import VueDroite

CAPTEUR, FICHIER, COUPLE = "capteur", "fichier", "couple"  # sens de la couleur dans un graphe
REGLABLES = frozenset({"couleur", "epaisseur", "trait", "symbole", "taille"})
REGLABLES_FICHIER = frozenset({"couleur", "epaisseur"})  # quand le trait désigne le capteur
REGLABLES_CAPTEUR = REGLABLES - REGLABLES_FICHIER
AUTRES = "Autres fichiers"  # hors des groupes comparés
SEUL = "\0"  # devant le nom d'un fichier comparé seul, pour ne pas le confondre avec un groupe
BANDE = "\1"  # devant le nom d'un groupe, à la place d'un fichier : sa bande de référence
BANDE_SEULE, BANDE_ET_COURBES = "seule", "avec"  # essais du groupe masqués, ou pâles derrière
GRIS_BANDE = "#404040"  # sur des essais de toutes les couleurs


def sans_extension(fichier: str) -> str:
    return fichier.rsplit(".", 1)[0]


class Habillage:
    """Couleur, trait et ligne de légende de chaque courbe. Partie de `ZoneGraphes`."""

    def attribuer(
        self,
        fichiers: list[str],
        groupes: dict[str, str] | None = None,
        seuls: Iterable[str] = (),
        rouges: frozenset[str] = frozenset(),
        nom_rouge: str = "",
        styles: dict[tuple, dict] | None = None,
    ) -> None:
        """Choisit la couleur de chaque fichier, sans rien tracer.

        `groupes` ({fichier: groupe}) donne une famille de couleurs à chaque groupe.
        Les fichiers `seuls` ont chacun la leur, même s'ils sont aussi dans un groupe.
        `rouges` : fichiers mis en avant en rouge, sous le nom `nom_rouge` dans la légende.
        `styles` : réglages à la main, par fichier (FICHIER, f), par capteur (CAPTEUR, c) ou par
        courbe (COUPLE, f, c), selon ce que désigne sa ligne de légende.
        """
        if groupes:
            seuls = {f: SEUL + f for f in seuls}
            groupes = {f: g for f, g in groupes.items() if f not in seuls} | seuls
        self._groupes = groupes
        self._rouges, self._nom_rouge, self._styles = rouges, nom_rouge, styles or {}
        self._numeros_groupes = {g: i for i, g in enumerate(dict.fromkeys((groupes or {}).values()))}
        self._rangs, tailles = {}, dict.fromkeys(self._numeros_groupes, 0)
        for f, g in (groupes or {}).items():  # rang stable, même si des fichiers sont décochés
            self._rangs[f] = tailles[g]
            tailles[g] += 1
        self._fichiers, self._nb_fichiers = list(fichiers), len(fichiers)
        self._numeros_fichiers.mettre_a_jour(fichiers)

    def section(self, fichier: str) -> str:
        """Groupe comparé auquel le fichier appartient ; vide pour un fichier seul."""
        if not self._groupes:
            return ""
        groupe = self._groupes.get(fichier, AUTRES)
        return "" if groupe.startswith(SEUL) else groupe

    def couleur_groupe(self, groupe: str) -> str:
        n = self._numeros_groupes.get(groupe)
        return gris(1) if n is None else nuance(n, len(self._numeros_groupes), 0)

    def couleur_fichier(self, fichier: str) -> str:
        """Couleur du fichier dans un graphe où elle le désigne, réglage à la main compris."""
        if fichier in self._rouges:
            return ROUGE
        return self._styles.get((FICHIER, fichier), {}).get("couleur") or self._teinte(fichier)

    def _teinte(self, fichier: str, nb: int = 1, i: int = 0) -> str:
        """Couleur automatique ; `i` parmi `nb` si le fichier a plusieurs couleurs."""
        groupe = (self._groupes or {}).get(fichier)
        rang = self._rangs[fichier] if groupe else self._numeros_fichiers[fichier]
        rang = rang * nb + i
        if groupe:
            return nuance(self._numeros_groupes[groupe], len(self._numeros_groupes), rang)
        return gris(rang) if self._groupes else couleur(rang)

    def _sens_couleur(self, graphe: Graphe) -> str:
        """Ce que la couleur distingue dans ce graphe : CAPTEUR, FICHIER ou les deux (COUPLE)."""
        plusieurs = len(graphe.y) > 1
        if graphe.disposition == PAR_FICHIER or (self._nb_fichiers == 1 and plusieurs):
            return CAPTEUR
        superpose = plusieurs and graphe.disposition != PAR_CAPTEUR
        if superpose and (graphe.points or len(graphe.y) > len(TRAITS)):
            return COUPLE  # le trait ne suffit pas à distinguer les capteurs
        return FICHIER

    def _style(self, c: Courbe, graphe: Graphe) -> tuple[str, list | None]:
        """Couleur, et type de trait s'il y a plusieurs capteurs dans le cadre."""
        nc = self._numeros_capteurs[graphe.nom][c.capteur]
        sens = self._sens_couleur(graphe)
        if sens == CAPTEUR:
            return couleur(nc), None
        plusieurs = graphe.disposition != PAR_CAPTEUR and len(graphe.y) > 1
        trait = TRAITS[nc % len(TRAITS)] if plusieurs else None
        if c.bande:
            return self._teinte_bande(c, graphe), trait
        if c.rouge:
            return ROUGE, trait
        if sens != COUPLE:
            return self._teinte(c.fichier), trait
        if self._groupes:
            return self._teinte(c.fichier, len(graphe.y), graphe.y.index(c.capteur)), trait
        return couleur(self._numeros_couples[graphe.nom][c.fichier, c.capteur]), trait

    def _teinte_bande(self, c: Courbe, graphe: Graphe) -> str:
        """Couleur du groupe. Devant ses essais, une autre nuance que les leurs."""
        groupe, seule = c.fichier.removeprefix(BANDE), self._bande == BANDE_SEULE
        couple = self._sens_couleur(graphe) == COUPLE
        if groupe:
            rang = 0 if seule else sum(g == groupe for g in self._groupes.values())
            if couple:
                rang = rang * len(graphe.y) + graphe.y.index(c.capteur)
            return nuance(self._numeros_groupes[groupe], len(self._numeros_groupes), rang)
        if couple:
            return couleur(self._numeros_couples[graphe.nom][BANDE, c.capteur])
        return couleur(0) if seule else GRIS_BANDE

    def _separe(self, graphe: Graphe) -> bool:
        """Vrai si la couleur désigne le fichier et le trait le capteur, chacun sur sa ligne."""
        plusieurs = len(graphe.y) > 1 and graphe.disposition != PAR_CAPTEUR
        return plusieurs and self._sens_couleur(graphe) == FICHIER

    def _aspect(self, c: Courbe, graphe: Graphe) -> Aspect:
        teinte, trait = self._style(c, graphe)
        if c.bande:
            regle = self._styles.get((CAPTEUR, c.capteur), {}) if self._separe(graphe) else {}
            return Aspect(teinte, TRAITS_NOMMES.get(regle["trait"]) if "trait" in regle else trait)
        a = Aspect(teinte, trait, not graphe.points, "rond" if graphe.points else "")
        sens = self._sens_couleur(graphe)
        if graphe.points and c.rouge and sens == COUPLE:  # ni couleur ni trait pour les distinguer
            formes = list(SYMBOLES)
            a.symbole = formes[self._numeros_capteurs[graphe.nom][c.capteur] % len(formes)]
        if self._separe(graphe):
            du_fichier = self._styles.get((FICHIER, c.fichier), {})
            du_capteur = self._styles.get((CAPTEUR, c.capteur), {})
            regle = {p: v for p, v in du_fichier.items() if p in REGLABLES_FICHIER}
            regle |= {p: v for p, v in du_capteur.items() if p in REGLABLES_CAPTEUR}
        else:
            cle = {CAPTEUR: (CAPTEUR, c.capteur), FICHIER: (FICHIER, c.fichier)}.get(sens)
            regle = self._styles.get(cle or (COUPLE, c.fichier, c.capteur), {})
        if "couleur" in regle and not (c.rouge and sens != CAPTEUR):
            a.couleur = regle["couleur"]
        if "trait" in regle:
            a.ligne = regle["trait"] != SANS
            a.trait = TRAITS_NOMMES.get(regle["trait"])
        if "symbole" in regle:
            a.symbole = "" if regle["symbole"] == SANS else regle["symbole"]
        if not a.ligne and not a.symbole:
            a.symbole = "rond"  # ni trait ni points : la courbe disparaîtrait
        a.epaisseur, a.taille = regle.get("epaisseur"), regle.get("taille")
        return a

    def _entrees(self, noms: list[str]) -> list[Entree]:
        """Légende commune à ces graphes : une seule ligne par fichier, même s'il est dans tous."""
        par_graphe = {n: [] for n in noms}
        for cle, courbes in self._courbes.items():
            if cle[0] in par_graphe:
                par_graphe[cle[0]] += courbes
        sens = {n: self._sens_couleur(self._graphes[n]) for n in noms}
        communs = [n for n in noms if sens[n] == FICHIER]
        entrees = self._lignes_fichiers([c for n in communs for c in par_graphe[n]], communs)
        for n in noms:
            graphe, courbes = self._graphes[n], par_graphe[n]
            titre = n if len(noms) > 1 else ""
            if sens[n] == COUPLE:
                lignes = self._lignes_fichiers(courbes, [n], avec_capteur=True)
            elif len(graphe.y) == 1 or (sens[n] == FICHIER and graphe.disposition == PAR_CAPTEUR):
                continue  # le capteur est déjà le titre de l'axe Y
            else:
                if sens[n] == CAPTEUR and graphe.disposition != PAR_FICHIER and courbes:
                    seul = sans_extension(courbes[0].fichier)
                    titre = f"{titre} · {seul}" if titre else seul
                titre = titre or ("Capteurs" if entrees else "")
                lignes = []
                for y in graphe.y:
                    siennes = [c for c in courbes if c.capteur == y]
                    if siennes:
                        a = self._aspect(siennes[0], graphe)
                        propre = sens[n] == CAPTEUR
                        lignes.append(
                            Entree(
                                self._nommer(y) + self._cote(siennes[0]),
                                a.couleur if propre else ENCRE,
                                a.trait,
                                a.ligne,
                                a.symbole,
                                a.epaisseur if propre else None,
                                cles=((CAPTEUR, y),),
                                reglables=REGLABLES if propre else REGLABLES_CAPTEUR,
                                courbes=siennes,
                            )
                        )
            entrees += [Entree(titre, titre=True)] if titre and lignes else []
            entrees += lignes
        toutes = [c for courbes in par_graphe.values() for c in courbes]
        if any(c.bande for c in toutes):
            entrees += [Entree(note, ligne=False) for note in self._notes_bande(toutes)]
        return entrees

    def _notes_bande(self, courbes: list[Courbe]) -> list[str]:
        """Comment lire la bande : dans la légende, donc aussi dans les images."""
        notes = ["Zone : ± 1 écart-type"]
        if any(c.bande and (c.bande.nombre < c.bande.essais).any() for c in courbes):
            notes.append("Clair : essais incomplets")
        if any(c.rouge for c in courbes):
            notes.append("Rouge exclu de la moyenne")
        if self._titre_temps == TEMPS:
            notes.append("Attention : essais non recalés")
        return notes

    @staticmethod
    def _cote(c: Courbe) -> str:
        """Axe sur lequel lire la courbe, quand le cadre en a deux."""
        if isinstance(c.vue, VueDroite):
            return " (axe droit)"
        return " (axe gauche)" if c.vue.droite else ""

    def _lignes_fichiers(
        self, courbes: list[Courbe], noms: list[str], avec_capteur: bool = False
    ) -> list[Entree]:
        """Une ligne par fichier (ou par courbe), le rouge en tête puis groupe par groupe."""
        lignes: dict = {}
        sections: dict[str, list[Courbe]] = {}
        separe = all(self._separe(self._graphes[n]) for n in noms)
        for c in courbes:
            groupe = (self._groupes or {}).get(c.fichier, AUTRES) if self._groupes else ""
            groupe = c.fichier.removeprefix(BANDE) if c.bande else groupe
            section = "" if c.rouge else groupe
            sections.setdefault(section, []).append(c)
            nom = self._nom_rouge if c.rouge else sans_extension(c.fichier)
            nom = c.fichier if c.bande else nom
            capteur = c.capteur if avec_capteur else ""
            cle = (section, nom, capteur)
            if cle not in lignes:
                graphe = next(g for g in map(self._graphes.get, noms) if c.capteur in g.y)
                a = self._aspect(c, graphe)
                if self._separe(graphe):  # le trait et les points sont sur la ligne du capteur
                    a.trait, a.ligne, a.symbole = None, True, ""
                if c.bande:  # le même groupe peut avoir moins d'essais pour certains capteurs
                    nb = sorted({b.bande.essais for b in courbes if b.bande and b.fichier == nom
                                 and capteur in ("", b.capteur)})  # fmt: skip
                    nom = f"Moyenne de {' à '.join(map(str, dict.fromkeys((nb[0], nb[-1]))))} essais"
                lignes[cle] = Entree(
                    f"{nom} · {self._nommer(capteur)}{self._cote(c)}" if capteur else nom,
                    a.couleur,
                    a.trait,
                    a.ligne,
                    a.symbole,
                    a.epaisseur,
                    reglables=(REGLABLES_FICHIER if separe else REGLABLES)
                    - ({"couleur"} if c.rouge else set()),
                    zone=c.bande is not None,
                    fichier=c.fichier,
                )
            entree = lignes[cle]
            reglee = (COUPLE, c.fichier, c.capteur) if avec_capteur else (FICHIER, c.fichier)
            if reglee not in entree.cles and not c.bande:
                entree.cles += (reglee,)
            entree.courbes.append(c)
            if entree.fichier != c.fichier:
                entree.fichier = None  # groupe entier en rouge
        # Les fichiers seuls n'ont pas de titre : avant les groupes, pour ne pas sembler en faire partie.
        ordre = ["", *sorted(self._numeros_groupes, key=lambda g: not g.startswith(SEUL)), AUTRES]
        entrees = []
        for section in sorted(sections, key=ordre.index):
            siennes = [e for cle, e in lignes.items() if cle[0] == section]
            if section and not section.startswith(SEUL):
                teinte = self.couleur_groupe(section)
                entrees.append(Entree(section, teinte, titre=True, courbes=sections[section]))
            siennes.sort(
                key=lambda e: (
                    not e.courbes[0].rouge,
                    not e.zone,
                    0 if e.zone else self._fichiers.index(e.courbes[0].fichier),
                )
            )
            if not section and self._nom_groupe and any(e.zone for e in siennes):
                premiere = next(i for i, e in enumerate(siennes) if e.zone)
                siennes.insert(premiere, Entree(self._nom_groupe, titre=True))
            entrees += siennes
        return entrees

    def _titre_x(self, x: str) -> str:
        return self._titre_temps if x == TEMPS else self._nommer(x)

    def _nommer(self, capteur: str) -> str:
        """Nom affiché partout : il signale un capteur lissé, à l'écran comme dans les images."""
        duree = self._lissages.get(capteur)
        return f"{capteur} (lissé {duree:g} s)" if duree else capteur
