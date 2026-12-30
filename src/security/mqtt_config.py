"""Configuration du client MQTT côté PC : compte (tâche 2) et, plus tard, TLS (tâche 3).

Les identifiants viennent de MQTT_USER / MQTT_PASSWORD, sinon de secrets/mqtt_comptes.json (compte « pc »). Rien n'est
jamais affiché ni journalisé. Sans identifiants, la connexion reste anonyme (refusée par un broker configuré en
allow_anonymous false).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FICHIER = ROOT / "secrets" / "mqtt_comptes.json"


def identifiants(compte: str = "pc"):
    u, p = os.environ.get("MQTT_USER"), os.environ.get("MQTT_PASSWORD")
    if u and p:
        return u, p
    try:
        d = json.loads(FICHIER.read_text(encoding="utf-8"))[compte]
        return d["user"], d["password"]
    except (OSError, KeyError, ValueError):
        return None


def reglages() -> dict:
    """config/mqtt_client.json : {"tls": bool, "port": int, "ca": chemin}. Absent -> connexion en clair sur le port demandé."""
    try:
        return json.loads((ROOT / "config" / "mqtt_client.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def port(defaut: int) -> int:
    r = reglages()
    return int(r["port"]) if r.get("tls") else defaut


def configurer(client, compte: str = "pc"):
    ident = identifiants(compte)
    if ident:
        client.username_pw_set(*ident)
    appliquer_tls(client)
    return client


def appliquer_tls(client):
    r = reglages()
    if r.get("tls"):
        import ssl
        # Vérification complète : chaîne jusqu'à la CA locale, nom d'hôte (SAN), validité. Pas de tls_insecure_set.
        client.tls_set(ca_certs=str(ROOT / r.get("ca", "certs/ca.crt")), cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    return client
