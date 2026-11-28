"""Copie les APK des applis gratuites de NE App Store dans les releases de ce dépôt public.

Pour chaque appli gratuite publiée (vue « catalogue »), on calcule l'adresse GitHub de sa dernière
version, avec la même formule que la fonction Supabase « download-url » (lienMiroir). Si GitHub n'a
pas encore ce fichier, on le télécharge une fois depuis Supabase, on vérifie son empreinte SHA-256,
puis on le dépose dans la release « <package>-<version_code> ».

Aucun secret : seule la clé publique (publishable) de la boutique est utilisée.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request

SUPABASE = "https://otiowqnowglprnwvrsrl.supabase.co"
CLE = "sb_publishable_ZckAKQXemvOr1BwFIQi9pQ_Tjm5YibG"
DEPOT = os.environ.get("GITHUB_REPOSITORY", "zeomar85-ops/ne-app-store-fichiers")


def propre(texte: str) -> str:
    """Même règle que propre() dans download-url : sans accents, lettres/chiffres/._- seulement."""
    t = unicodedata.normalize("NFD", texte)
    t = re.sub("[̀-ͯ]", "", t)
    t = re.sub(r"[^A-Za-z0-9._-]+", "-", t).strip("-")
    return t or "appli"


def appel(url: str, corps: dict | None = None):
    req = urllib.request.Request(url, headers={"apikey": CLE, "Content-Type": "application/json"},
                                 data=json.dumps(corps).encode() if corps is not None else None)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


class SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def existe_sur_github(url: str) -> bool:
    ouvreur = urllib.request.build_opener(SansRedirection)
    try:
        with ouvreur.open(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return e.code in (301, 302)


def gh(*args: str, verifier=True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args, "--repo", DEPOT], check=verifier, capture_output=True, text=True)


def main() -> int:
    applis = appel(f"{SUPABASE}/rest/v1/catalogue?select=id,package_name,titre,prix_fcfa,version_code,"
                   "version_name,apk_sha256&prix_fcfa=eq.0")
    erreurs = 0
    for a in applis:
        tag = f"{a['package_name']}-{a['version_code']}"
        nom = f"{propre(a['titre'])}-{propre(a['version_name'])}.apk"
        lien = f"https://github.com/{DEPOT}/releases/download/{tag}/{nom}"
        if existe_sur_github(lien):
            print(f"déjà copié : {nom} ({tag})")
            continue
        try:
            info = appel(f"{SUPABASE}/functions/v1/download-url", {"app_id": a["id"], "miroir": True})
            if info.get("version_code") != a["version_code"]:
                print(f"::warning::{tag} : version changée entre-temps, on réessaiera au prochain passage")
                continue
            with tempfile.TemporaryDirectory() as dossier:
                fichier = os.path.join(dossier, nom)
                urllib.request.urlretrieve(info["url"], fichier)
                empreinte = hashlib.sha256(open(fichier, "rb").read()).hexdigest()
                attendu = (a.get("apk_sha256") or "").lower()
                if attendu and empreinte != attendu:
                    raise RuntimeError(f"empreinte SHA-256 différente ({empreinte} au lieu de {attendu})")
                if gh("release", "view", tag, verifier=False).returncode != 0:
                    gh("release", "create", tag, "--title", f"{a['titre']} {a['version_name']}",
                       "--notes", f"Copie de l'APK publié sur NE App Store.\nSHA-256 : {empreinte}")
                gh("release", "upload", tag, fichier, "--clobber")
            print(f"copié : {nom} ({tag})")
        except Exception as e:  # une appli en erreur ne bloque pas les autres
            erreurs += 1
            print(f"::error::{tag} : {e}")
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
