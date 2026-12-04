# Bot qui surveille les désistements de rendez-vous "Permis de conduire"
# à la Ville d'Ath (retrait du permis définitif, service Population)
# et envoie un mail urgent si un créneau avant DATE_LIMITE_ATH se libère.
# Il ne réserve JAMAIS rien : il regarde seulement.
#
# Ath utilise la plateforme Socaly / Nexcalia (www.ath.be/rdv).
# Pas besoin de compte ni de navigateur : le widget lit une API publique.

import os
import sys
import json
import smtplib
import datetime
import urllib.request
import urllib.parse
from email.mime.text import MIMEText

# --- Config (vient des Secrets / variables GitHub, les mêmes que le bot AIBV) ---
GMAIL = os.environ["GMAIL_ADRESSE"]
GMAIL_MDP = os.environ["GMAIL_MDP_APP"]

# Lien à ouvrir pour réserver
URL_RDV = "https://www.ath.be/rdv"

# Identifiants Socaly de la Ville d'Ath (lus sur www.socaly.be/widget/ville-ath)
API = "https://www.socaly.be/api"
COMPANY_ID = 7643     # Ville d'Ath
SERVICE_ID = 4860     # "Permis de conduire (1 RDV par personne)"
DUREE = 4             # durée du RDV en minutes (valeur du service)

# Date limite : on cherche un créneau AVANT celle-ci
# (par défaut : dans les 7 prochains jours)
_limite = os.environ.get("DATE_LIMITE_ATH")
DATE_LIMITE = (
    datetime.date.fromisoformat(_limite) if _limite
    else datetime.date.today() + datetime.timedelta(days=7)
)

# Fichier qui garde les créneaux déjà envoyés par mail (sauvegardé entre les runs)
FICHIER_DEJA = "deja_envoye_ath.txt"

JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def appeler_api(chemin):
    req = urllib.request.Request(
        API + chemin,
        headers={"Accept": "application/json", "X-localization": "fr", "User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def creneaux_du_mois(mois, annee):
    # Même appel que le calendrier du widget (agent -1 = "peu importe")
    jours = appeler_api(
        f"/company/{COMPANY_ID}/services/{SERVICE_ID}/agents/available/"
        f"{mois}/{annee}/?service_duration={DUREE}"
    )
    trouves = []  # (date, "HH:MM")
    for jour in jours:
        if jour.get("day-disabled"):
            continue  # jour complet ou fermé
        date = datetime.date.fromisoformat(jour["full_date"])
        for o in (jour.get("openings") or {}).get("freetime_html") or []:
            for heure in o.get("possible_booking_time") or []:
                trouves.append((date, heure))
    return trouves


def essayer(fonction, *args):
    # Si le site répond mal, on réessaie jusqu'à 3 fois
    import time
    for tentative in range(3):
        try:
            return fonction(*args)
        except Exception as e:
            if tentative == 2:
                raise
            print(f"  (site lent, nouvel essai : {e})")
            time.sleep(15)


def mois_a_verifier():
    # Du mois courant jusqu'au mois de la date limite
    aujourdhui = datetime.date.today()
    m, a = aujourdhui.month, aujourdhui.year
    while (a, m) <= (DATE_LIMITE.year, DATE_LIMITE.month):
        yield m, a
        m += 1
        if m > 12:
            m, a = 1, a + 1


def envoyer_mail(creneaux):
    creneaux.sort()
    d0, h0 = creneaux[0]
    par_jour = {}
    for d, h in creneaux:
        par_jour.setdefault(d, []).append(h)
    lignes = [
        f"- {JOURS_FR[d.weekday()]} {d.strftime('%d/%m/%Y')} : {', '.join(hs)}"
        for d, hs in sorted(par_jour.items())
    ]
    corps = (
        "Créneaux libérés (Ville d'Ath - Permis de conduire) avant le "
        + DATE_LIMITE.strftime("%d/%m/%Y") + " :\n\n"
        + "\n".join(lignes)
        + "\n\nRéserve vite : " + URL_RDV
        + "\n(Population > Permis de conduire)"
    )
    msg = MIMEText(corps, "plain", "utf-8")
    msg["Subject"] = f"URGENT - RDV permis Ath dispo le {d0.strftime('%d/%m/%Y')} à {h0}"
    msg["From"] = GMAIL
    msg["To"] = GMAIL
    msg["X-Priority"] = "1"
    msg["Importance"] = "High"
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(GMAIL, GMAIL_MDP)
        s.send_message(msg)


def alarme(titre, texte):
    # Alarme Pushover "urgence" : sonne même en silencieux / ne pas déranger
    # (alertes critiques iPhone) et se répète toutes les 30 s jusqu'à ce que
    # tu appuies sur "Acknowledge" (pendant 1 h max).
    # Ne fait rien si les secrets PUSHOVER_* ne sont pas configurés.
    user = os.environ.get("PUSHOVER_USER")
    token = os.environ.get("PUSHOVER_TOKEN")
    if not (user and token):
        return
    data = urllib.parse.urlencode({
        "token": token, "user": user,
        "title": titre, "message": texte,
        "priority": 2, "retry": 30, "expire": 3600,
        "sound": "persistent",
        "url": URL_RDV, "url_title": "Réserver",
    }).encode()
    try:
        with urllib.request.urlopen("https://api.pushover.net/1/messages.json", data, timeout=30) as r:
            print("Alarme envoyée :", r.status)
    except Exception as e:
        print(f"ERREUR alarme Pushover : {e}")


def mail_test():
    # Mail de test : vérifie que l'envoi Gmail marche (variable MAIL_TEST=1)
    msg = MIMEText(
        "Ceci est un mail de TEST du bot RDV permis Ath.\n"
        "Si tu le reçois, l'envoi marche : tu seras prévenu dès qu'un créneau se libère.\n\n"
        "Lien de réservation : " + URL_RDV,
        "plain", "utf-8",
    )
    msg["Subject"] = "TEST - Bot RDV permis Ath"
    msg["From"] = GMAIL
    msg["To"] = GMAIL
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(GMAIL, GMAIL_MDP)
        s.send_message(msg)
    print("Mail de test envoyé !")


def main():
    if os.environ.get("MAIL_TEST") == "1":
        mail_test()
    if os.environ.get("ALARME_TEST") == "1":
        alarme("TEST - Bot RDV permis Ath", "Ceci est un test : l'alarme marche.")

    resultats = []  # (date, heure)
    erreurs = 0
    total = 0
    aujourdhui = datetime.date.today()

    for mois, annee in mois_a_verifier():
        total += 1
        try:
            creneaux = essayer(creneaux_du_mois, mois, annee)
            bons = [(d, h) for d, h in creneaux if aujourdhui <= d < DATE_LIMITE]
            print(f"{mois:02d}/{annee} : {len(creneaux)} créneaux dispo, {len(bons)} avant la limite")
            resultats += bons
        except Exception as e:
            erreurs += 1
            print(f"ERREUR {mois:02d}/{annee} : {e}")

    # On n'envoie un mail que pour les créneaux pas encore signalés
    deja = set()
    if os.path.exists(FICHIER_DEJA):
        deja = set(open(FICHIER_DEJA, encoding="utf-8").read().split())
    cles = {f"{d.isoformat()}|{h}" for d, h in resultats}
    nouveaux = [r for r in resultats if f"{r[0].isoformat()}|{r[1]}" not in deja]

    if nouveaux:
        premier = min(nouveaux)
        alarme(
            "RDV permis Ath libre !",
            f"{JOURS_FR[premier[0].weekday()]} {premier[0].strftime('%d/%m')} à {premier[1]}"
            f" ({len(nouveaux)} créneau(x)). Réserve vite !",
        )
        envoyer_mail(nouveaux)
        print(f"Mail envoyé ! ({len(nouveaux)} nouveaux créneaux)")
    elif resultats:
        print("Créneaux déjà signalés, pas de nouveau mail")
    else:
        print("Rien avant la limite")

    # On garde les créneaux dispo maintenant (si un créneau part puis revient, nouveau mail)
    if erreurs < total:
        with open(FICHIER_DEJA, "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(cles)))

    # Si tout a planté, on fait échouer le run (GitHub t'enverra un mail d'erreur)
    if erreurs == total:
        sys.exit(1)


if __name__ == "__main__":
    main()
