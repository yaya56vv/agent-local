"""Voix d'Agent Local : lit les reponses a voix haute avec une voix Microsoft (edge-tts), phrase par phrase.

La reponse est decoupee en phrases pendant qu'elle s'ecrit : chaque phrase terminee part a la synthese
pendant que la suivante s'ecrit. L'audio (mp3) est envoye a la fenetre, qui le joue dans l'ordre.
Note : les voix Microsoft passent par le service en ligne de Microsoft (le texte de la reponse y est envoye).
"""
import asyncio
import base64
import os
import re
import subprocess
import sys
import time
import unicodedata
from datetime import datetime

import edge_tts
import httpx
from langue import t as tr

import reseau

# Voix de secours SANS Internet (facultative) : un serveur XTTS local installe a part par l'utilisateur
# (config.json : voix.xtts). Non fourni : le modele XTTS-v2 interdit tout usage commercial (THIRD_PARTY_NOTICES.md).

FIN_DE_PHRASE = re.compile(r"[.!?…:;](?=\s)|\n")
SECOURS_DUREE = 300   # secondes de voix de secours avant de reessayer la voix principale
PHRASE_MAX = 120      # caracteres par envoi a la synthese (12/12/2026 : toute la reponse, 2 280 caracteres, etait
                      # partie d'un bloc ; la voix de secours ne l'avait pas lue au bout de 4 min). XTTS synthetise
                      # environ deux fois plus lentement qu'il ne parle (0,14 s par caractere mesure) : 120 caracteres
                      # font un premier son vers 12 s
PHRASE_MIN = 25       # un morceau plus court (numero de verset, titre) est joint au suivant
DELAI_SECOURS = 20     # secondes par phrase au moins, 0,25 s par caractere pour une longue (environ deux fois le temps
                      # mesure) ; au-dela, la phrase est sautee (notee) et la suivante part


def delai_pour(phrase):
    return max(DELAI_SECOURS, round(0.25 * len(phrase)))


def _noter(ligne):
    """Une ligne dans la sortie d'Agent Local (app_sortie.log), en UTF-8, sans jamais lever : la voix continue."""
    try:
        sys.stdout.buffer.write(f"{datetime.now():%H:%M:%S} voix {ligne}\n".encode("utf-8"))
        sys.stdout.flush()
    except Exception:
        pass


# 8g (seance 14.3 : « C, deux-points, barre oblique inverse... » tres desagreable) : a voix haute, un chemin, une
# adresse web, une adresse mail ou un identifiant devient un nom court ; le texte ecrit garde le chemin exact.
_SEGMENT = r"[^\\/\n:*?\"<>|]+"
_CHEMIN_FICHIER = re.compile(rf"(?:[A-Za-z]:)?(?:\\{_SEGMENT}|{_SEGMENT}\\)(?:{_SEGMENT}\\)*?"
                             r"([^\\/\n:*?\"<>|]{1,80}?)\.([A-Za-z0-9]{2,5})\b")
_CHEMIN_DOSSIER = re.compile(r"(?:[A-Za-z]:\\|\b[\w'-]+\\)(?:[^\\\n:*?\"<>|]+\\)*"
                             r"([A-ZÀ-Ý0-9][\w'-]*(?: [A-ZÀ-Ý0-9][\w'-]*)*)\\?")
_LIEN = re.compile(r"https?://(?:www\.)?([^/\s)\]>»]+)\S*")
_MAIL = re.compile(r"\b[\w.+-]+@([\w-]+)\.[\w.-]+\b")
_IDENTIFIANT = re.compile(r"\b(?:(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{12,}|"
                          r"(?=\w*[a-z]\w*[A-Z]\w*[A-Z])[A-Za-z0-9]{12,})\b")   # avec chiffres, ou casse melee
_REDIT = re.compile(r"\b([Dd]ossier|[Ff]ichier) (ton dossier|le fichier)\b")   # « Dossier ton dossier Bilans »
ADRESSES_UTILISATEUR = {}   # {adresse: compte}, rempli par app.py (preparation.adresses_utilisateur)


def _mail_dit(m):
    compte = ADRESSES_UTILISATEUR.get(m.group(0).lower())
    return f"ta boîte {compte.capitalize()}" if compte else f"une adresse {m.group(1).capitalize()}"


def _site(hote):
    """« www.exemple.org » -> « exemple » : le nom du site, sans l'adresse (12/12/2026 : « exemple point org »)."""
    nom = re.sub(r"\.[a-z]{2,4}$", "", hote.lower().split(":")[0])
    return nom.replace(".", " ")


def pour_la_voix(texte):
    """Les noms courts a la place des chemins, adresses et identifiants (seulement ce qui est lu a voix haute)."""
    t = _LIEN.sub(lambda m: f"le site {_site(m.group(1))}", texte)
    t = _MAIL.sub(_mail_dit, t)
    t = _CHEMIN_FICHIER.sub(lambda m: f"le fichier {m.group(1).strip()}", t)
    t = _CHEMIN_DOSSIER.sub(lambda m: f"ton dossier {m.group(1)}", t)
    t = _REDIT.sub(lambda m: m.group(2).capitalize() if m.group(1)[0].isupper() else m.group(2), t)
    return _IDENTIFIANT.sub("un identifiant", t)


def nettoyer(texte):
    """Retire ce qui ne se prononce pas : mise en forme Markdown, chemins et adresses (noms courts), emojis."""
    t = re.sub(r"```.*?```", " ", texte, flags=re.S)                 # blocs de code
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)                    # [texte](lien) -> texte
    t = pour_la_voix(t)
    t = re.sub(r"^\s{0,3}(#{1,6}|>|[-*•]|\d+[.)])\s+", "", t, flags=re.M)  # titres, citations, puces
    t = re.sub(r"[*_`~|#]", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)  # emojis
    t = unicodedata.normalize("NFKC", t)                             # exposants (« 2ᵉ » -> « 2e »), ligatures
    t = re.sub(r"\s*[—–]\s*", ", ", t)                                 # tirets longs -> pause
    t = re.sub(r"[\[\]{}<>/\\^=+]", " ", t)                            # signes qui ne se disent pas
    t = re.sub(r"(?:\s*,){2,}", ",", t)
    return re.sub(r"\s+", " ", t).strip(" ,")


def _couper_long(phrase):
    """Une phrase de plus de PHRASE_MAX caracteres coupee a une virgule (ou un espace) avant la limite."""
    morceaux = []
    while len(phrase) > PHRASE_MAX:
        coupe = max(phrase.rfind(s, 0, PHRASE_MAX) for s in (", ", "; ", " « ", " » "))
        if coupe < PHRASE_MAX // 3:
            coupe = phrase.rfind(" ", 0, PHRASE_MAX)
        if coupe <= 0:
            coupe = PHRASE_MAX
        morceaux.append(phrase[:coupe + (1 if phrase[coupe:coupe + 1] in ",;" else 0)].strip())
        phrase = phrase[coupe + 1:].strip()
    return morceaux + ([phrase] if phrase else [])


def phrases(texte):
    """Le texte d'une reponse -> les phrases a lire, nettoyees, de PHRASE_MAX caracteres au plus, dans l'ordre (12/12/2026 :
    pour la voix principale comme pour celle de secours). Un morceau trop court est joint au suivant."""
    sortie, courant = [], ""
    for morceau in re.split(r"(?<=[.!?…:;])\s+|\n+", texte):
        propre = nettoyer(morceau).lstrip("» ")   # fin de citation restee au debut du morceau
        if not propre:
            continue
        courant = f"{courant} {propre}".strip()
        if len(courant) >= PHRASE_MIN:
            sortie += _couper_long(courant)
            courant = ""
    if len(courant) > 1:
        sortie += _couper_long(courant)
    return sortie


class Voix:
    def __init__(self, conf, pousser):
        self.nom = conf.get("nom", "fr-FR-HenriNeural") if conf.get("active", True) else ""
        self.vitesse = conf.get("vitesse", "+0%")
        self.choix = conf.get("choix", {"fr-FR-HenriNeural": "Henri"})
        xtts = conf.get("xtts", {})
        self.xtts_url = xtts.get("url") or "http://127.0.0.1:8771/"
        self.xtts_serveur, self.xtts_python = xtts.get("serveur", ""), xtts.get("python", "")
        self.xtts_licence = xtts.get("licence_acceptee") is True   # case cochee dans l'assistant (CPML, non commercial)
        self.pousser = pousser          # envoie une liste d'evenements a la fenetre
        self.tampon = ""
        self.file = asyncio.Queue()
        self.generation = 0             # change a chaque arret : l'audio d'avant est abandonne
        self.erreur_signalee = False
        self.secours_jusqua = 0.0       # tant que l'heure est avant cette valeur : voix de secours locale
        self.numero = 0                 # numero de chaque phrase, pour la verifier dans la sortie d'Agent Local
        self.demarrage = asyncio.Lock()   # un seul demarrage du serveur XTTS a la fois

    def regler(self, nom):
        self.nom = nom if nom in self.choix else ""
        if not self.nom:
            self.vider()

    def ajouter(self, morceau):
        if not self.nom:
            return
        self.tampon += morceau
        fins = list(FIN_DE_PHRASE.finditer(self.tampon))
        if fins and fins[-1].end() >= 25:
            coupe = fins[-1].end()
            self._envoyer(self.tampon[:coupe])
            self.tampon = self.tampon[coupe:]

    def terminer(self):
        if self.tampon:
            self._envoyer(self.tampon)
        self.tampon = ""

    def vider(self):
        self.tampon = ""
        self.generation += 1
        while not self.file.empty():
            _, numero, phrase = self.file.get_nowait()
            if time.monotonic() < self.secours_jusqua:
                _noter(f"phrase {numero} abandonnee (Stop ou nouvelle demande) : {phrase}")
        self.pousser([{"type": "voix_stop"}])

    def _envoyer(self, texte):
        for phrase in phrases(texte):
            self.numero += 1
            self.file.put_nowait((self.generation, self.numero, phrase))

    async def preparer(self):
        """Au lancement d'Agent Local (12/12/2026) : si la voix principale ne peut pas repondre (Internet coupe, service
        de Microsoft injoignable), la voix de secours est demarree et chauffee tout de suite, avant la premiere demande : sinon la
        premiere phrase attendait le demarrage a froid du serveur XTTS (23,6 s mesurees)."""
        if not self.nom:
            return
        if await asyncio.to_thread(reseau.internet_ok):
            try:
                await asyncio.wait_for(self._principale("Bonjour."), 15)
                return
            except Exception:
                pass
        self.secours_jusqua = time.monotonic() + SECOURS_DUREE
        _noter("voix principale injoignable au lancement : la voix de secours est demarree tout de suite")
        try:
            debut = time.monotonic()
            await self._secours("Bonjour.", delai=180)   # chauffe : le premier son est jete
            _noter(f"voix de secours prete en {time.monotonic() - debut:.1f} s")
        except Exception as e:
            _noter(f"la voix de secours ne demarre pas ({e})")

    async def _principale(self, phrase):
        audio = bytearray()
        async for bloc in edge_tts.Communicate(phrase, self.nom, rate=self.vitesse).stream():
            if bloc["type"] == "audio":
                audio.extend(bloc["data"])
        return audio

    async def ouvrier(self):
        while True:
            generation, numero, phrase = await self.file.get()
            if generation != self.generation or not self.nom:
                if time.monotonic() < self.secours_jusqua:
                    _noter(f"phrase {numero} abandonnee (Stop ou nouvelle demande) : {phrase}")
                continue
            audio, format_audio = bytearray(), "mpeg"
            secours = time.monotonic() < self.secours_jusqua
            self.pousser([{"type": "voix_etat", "etat": "prepare", "voix": tr("voix.nom_secours") if secours else self.choix.get(self.nom, self.nom)}])
            if not secours:
                try:
                    audio = await self._principale(phrase)
                    self.erreur_signalee = False
                except Exception:
                    audio = bytearray()
                    self.secours_jusqua = time.monotonic() + SECOURS_DUREE   # la voix principale reessaye dans 5 minutes
                    if not self.erreur_signalee:
                        self.erreur_signalee = True
                        self.pousser([{"type": "voix_erreur", "texte": tr("voix.voix_henri_injoignable_internet_coupe")}])
            if not audio:   # voix de secours locale XTTS, sans Internet
                _noter(f"phrase {numero} envoyee a la voix de secours : {phrase}")
                self.pousser([{"type": "voix_etat", "etat": "prepare", "voix": tr("voix.nom_secours")}])
                try:
                    debut = time.monotonic()
                    audio, format_audio = await self._secours(phrase), "wav"
                    _noter(f"phrase {numero} lue par la voix de secours en {time.monotonic() - debut:.1f} s"
                           + ("" if generation == self.generation else ", abandonnee (Stop ou nouvelle demande)"))
                except httpx.TimeoutException:
                    _noter(f"phrase {numero} sautee : la voix de secours n'a pas repondu en {delai_pour(phrase)} s ; "
                           "phrase suivante")
                    self.pousser([{"type": "voix_etat", "etat": "erreur", "voix": tr("voix.nom_secours"),
                                   "texte": tr("voix.phrase_sautee", delai=delai_pour(phrase))}])
                    continue
                except Exception as e:
                    _noter(f"phrase {numero} perdue, voix de secours en erreur ({e})")
                    self.pousser([{"type": "voix_etat", "etat": "erreur", "voix": tr("voix.nom_secours"),
                                   "texte": tr("voix.voix_de_secours_indisponible_le", e=e)}])
                    self.pousser([{"type": "voix_erreur", "texte": tr("voix.voix_de_secours_indisponible_le", e=e)}])
                    continue
            if generation == self.generation and audio:
                self.pousser([{"type": "voix", "audio": base64.b64encode(audio).decode(), "format": format_audio}])

    async def _secours(self, phrase, delai=None):
        """Phrase lue par le serveur XTTS local (s'il est installe), qui est demarre s'il est eteint ; le delai ne
        compte qu'a partir de l'envoi de la phrase (le demarrage a froid a le sien)."""
        async with httpx.AsyncClient(timeout=httpx.Timeout(delai or delai_pour(phrase), connect=3)) as client:
            async with self.demarrage:
                await self._demarrer_secours(client)
            r = await client.post(self.xtts_url.rstrip("/") + "/wav", content=phrase.encode("utf-8"),
                                  headers={"Content-Type": "text/plain; charset=utf-8"})
            r.raise_for_status()
            return r.content

    async def _demarrer_secours(self, client):
        """Le serveur XTTS, demarre s'il est eteint (premier chargement du modele : jusqu'a 3 minutes)."""
        try:
            await client.get(self.xtts_url, timeout=3)
            return
        except Exception:
            pass
        if not (self.xtts_serveur and self.xtts_python and self.xtts_licence):
            raise RuntimeError(tr("voix.aucune_voix_de_secours_hors"))
        _noter("demarrage du serveur XTTS (voix de secours)")
        subprocess.Popen([self.xtts_python, self.xtts_serveur], cwd=os.path.dirname(self.xtts_serveur),
                         env={**os.environ, "XTTS_LICENCE_ACCEPTEE": "1"},
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(90):
            await asyncio.sleep(2)
            try:
                await client.get(self.xtts_url, timeout=3)
                return
            except Exception:
                pass
        raise RuntimeError(tr("voix.le_serveur_xtts_ne_demarre"))
