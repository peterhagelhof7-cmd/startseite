# startseite

[![Release](https://img.shields.io/github/v/release/peterhagelhof7-cmd/startseite?label=Release)](https://github.com/peterhagelhof7-cmd/startseite/releases/latest)
[![Lizenz: GPL-3.0](https://img.shields.io/github/license/peterhagelhof7-cmd/startseite?label=Lizenz)](LICENSE)
![Proxmox VE](https://img.shields.io/badge/Proxmox%20VE-LXC-E57000?logo=proxmox&logoColor=white)
![Debian 13](https://img.shields.io/badge/Debian-13-A81D33?logo=debian&logoColor=white)
![Python](https://img.shields.io/badge/Python-FastAPI-3776AB?logo=python&logoColor=white)

Startseite fürs Team im eigenen Netz: **Links in Gruppen** für alle, ein **Projekttracker**,
**nmap-Scans** und **Syslog-Dateien** aus einer SMB-Freigabe übersichtlich im Browser – als schlanker LXC-Container auf Proxmox VE, installiert
mit **einem Befehl**.

```sh
bash -c "$(curl -fsSL https://raw.githubusercontent.com/peterhagelhof7-cmd/startseite/main/pve-install.sh)"
```

📘 **[Admin-Guide](docs/admin-guide.md)** – Einrichtung, Scans ablegen, Passwörter, Updates, Sicherung, Fehlersuche

## Features

**Links**
- Links in **Gruppen**, Anzeigename und Notiz frei wählbar, Öffnen im **neuen Tab**
- **Lesen für alle, Bearbeiten mit Passwort** – anlegen, umbenennen, löschen, Drag & Drop
- **Adress-Vorlagen je Gruppe** (http/https + Präfix/Suffix): `kunde1` → `https://kunde1.dyndns.org`
- **Alle Links einer Gruppe öffnen** mit einem Klick
- **Eigene Links** für Besucher ohne Bearbeiten-Recht – nur für sie sichtbar, im Browser gespeichert, mit Sichern/Laden als Datei
- **Eigene Gruppen-Anordnung** und **Farbmarkierung je Gruppe** – persönlich je Besucher, ohne Anmeldung (Cookie)
- Schnellfilter (`/`), Export/Import als JSON

**Projekttracker**
- Tabelle mit **Kunde, Projekt, zugewiesen, Datum, Status** – lesen für alle, pflegen mit Passwort
- **Volltextsuche** über alle Spalten und **Filter je Spalte** (Text, Datumsbereich, Status inkl. „nicht erledigt“)
- Sortieren per Klick auf die Spaltenköpfe, Filterzustand steht in der Adresse (Link teilbar), CSV-Export

**nmap-Scans**
- Ablage über die **SMB-Freigabe** `\\<container>\nmap`, Ordnerstruktur frei
- Aufbereitete **Scan-Ansicht**: Hosts, Ports, Dienste/Versionen, OS, NSE-Skripte, Traceroute – sortier- und filterbar
- **Suche über alle Scans** nach Port, Netz/IP oder Text
- **Vergleich zweier Scans**: neue/verschwundene Hosts, geöffnete/geschlossene Ports, geänderte Dienste
- **Automatische Scans**: die startseite scannt selbst – eigenes Netz oder feste Ziele, alle N Stunden, mit „Jetzt scannen“
- **Housekeeper**: höchstens N Scans je Ordner, die ältesten werden gelöscht
- Abgebrochene Scans werden angezeigt, XML-Download, Druckansicht

**Syslog**
- **Syslog-Dateien aus rsyslog** in derselben Ablage: `*.log` und rotierte `*.log-JJJJMMTT.gz` (auch `.log.1`, `.log.1.gz`)
- Viewer mit Zeit, Host, Programm, Meldung – **Suche** (Wörter, Ausschluss, Phrase), Filter nach **Host**, **Programm**, **Stufe**
- Neueste oben, Blättern zu älteren Zeilen, **live** neu laden, gz wird beim Lesen entpackt, Download

**Oberfläche & Betrieb**
- **Datum und Uhrzeit per NTP** in der Kopfleiste – unabhängig von der Uhr des eigenen PCs
- **Kraftstoffpreise** in der Kopfleiste (optional): günstigste offene Tankstelle je Sorte, alle 10 Minuten neu – mit eigenem Tankerkönig-Key
- **Hintergrundbild** per Upload in den Einstellungen, mit Abdunkeln; Hell/Dunkel nach System
- **Geführte Installation** auf Proxmox VE (Netzwerk, Hostname, Passwörter, Updates)
- **Automatische Updates**: startseite aus GitHub-Releases, Debian-Sicherheitsupdates
- **Nur HTTP**, HTTPS wird auf HTTP umgeleitet (Zertifikat selbstsigniert, beim ersten Start erzeugt)
- Unprivilegierter Container, ~80 MB RAM im Betrieb
- Fußleiste mit Version (→ Änderungen), GitHub und Lizenz

## Funktionen im Detail

- **Links**: oft besuchte Webseiten in **Gruppen**, Anzeigename frei wählbar, optionale Notiz.
  Lesen darf jeder, **Bearbeiten** (anlegen, umbenennen, löschen, per Drag & Drop sortieren und
  zwischen Gruppen verschieben, Export/Import als JSON) nur mit Passwort. Links öffnen in einem
  neuen Tab. Filterfeld mit `/`, Enter öffnet den ersten Treffer.
- **Alle öffnen**: Der Knopf ⧉ im Kopf einer Gruppe öffnet alle (gefilterten) Links der Gruppe in
  neuen Tabs. Browser erlauben pro Klick nur einen neuen Tab – beim ersten Mal die Pop-ups für die
  Startseite erlauben (Symbol rechts in der Adressleiste), danach öffnen sich alle. Ab 11 Links wird nachgefragt.
- **Adress-Vorlage je Gruppe**: Protokoll (http/https), Präfix und Suffix, z. B. `https://` + Suffix
  `dyndns.org`. In so einer Gruppe gibt man beim Link nur den Namensteil ein (`kunde1` →
  `https://kunde1.dyndns.org`); der Anzeigename wird daraus übernommen, wenn er leer bleibt.
  Ein Punkt wird automatisch ergänzt (Suffix `dyndns.org` → `kunde1.dyndns.org`, Suffix `:8443` →
  `kunde1:8443`, Präfix `fw-` → `fw-kunde1`). Ändert man die Vorlage später (z. B. http → https),
  ändern sich alle Links der Gruppe mit. Eine vollständige Adresse (`https://…`) bleibt auch in
  Vorlagen-Gruppen möglich und wird nicht verändert.
- **Datum und Uhrzeit** in der Kopfleiste, vom NTP-Server: Die Startseite fragt alle 15 Minuten den
  eingestellten NTP-Server ab (Standard `de.pool.ntp.org`, UDP 123 ausgehend nötig); der Browser
  rechnet die Abweichung der eigenen PC-Uhr heraus. Tooltip der Uhr: Server, Stratum, letzte Abfrage,
  Abweichung des PCs. Ist der NTP-Server nicht erreichbar, wird die Zeit gelb und die Server-Uhr gilt.
- **Einstellungen** (⚙ oben rechts, nur mit Bearbeiten-Passwort): Hintergrundbild hochladen
  (JPG/PNG/WebP, max. 15 MB, gilt für alle Seiten) oder entfernen, Abdunkeln 0–80 %, NTP-Server.
- **Kraftstoffpreise** (optional) in der Mitte der Kopfleiste: günstigste offene Tankstelle je Sorte (E10, E5,
  Diesel wählbar), Klick zeigt alle ausgewählten (höchstens 10). Quelle ist
  [Tankerkönig](https://www.tankerkoenig.de) mit Daten der Markttransparenzstelle für Kraftstoffe (CC BY 4.0).
  Jede Installation braucht einen eigenen kostenlosen [API-Key](https://onboarding.tankerkoenig.de); ohne Key ist
  die Anzeige aus. Offene Seiten holen die Preise alle 10 Minuten; der Server fragt für alle Besucher nur einmal ab,
  und nur solange jemand die Seite offen hat.
- **Eigene Anordnung**: Jeder kann sich die Gruppen ohne Anmeldung am Griff ⠿ selbst anordnen.
  Die Reihenfolge wird im Cookie `startseite_layout` gespeichert (10 Jahre, nur dieser Browser);
  „Standard-Anordnung“ verwirft sie. Neu angelegte Gruppen erscheinen hinten. Im Bearbeiten-Modus
  wird die Standard-Reihenfolge für alle geändert.
  Mehrere Gruppen lassen sich **in eine Spalte untereinander** legen: Gruppe auf die obere oder untere
  Hälfte einer anderen ziehen; auf deren linken oder rechten Rand gezogen bekommt sie wieder eine eigene Spalte.
- **Eigene Links**: Wer kein Bearbeiten-Passwort hat, legt sich über „+ Eigener Link“ Links nur für
  sich an. Sie erscheinen in der Gruppe „Eigene Links“ (gestrichelter Rand, standardmäßig vorne) und
  lassen sich bearbeiten, löschen, per Griff sortieren, farbig markieren und mit „alle öffnen“ starten;
  die Gruppe kann wie alle anderen persönlich angeordnet werden. Gespeichert in den Cookies
  `startseite_my0` … `startseite_my3` (bis ca. 150 Links, 10 Jahre) – also **nur in diesem Browser**
  auf diesem PC. Mit ⇩ sichert man sie als Datei, mit ⇧ lädt man sie in einen anderen Browser
  (vorhandene Adressen werden übersprungen; auch ein Export der gemeinsamen Links kann geladen werden).
  Andere Besucher sehen die eigenen Links nicht; auf dem Server wird nichts davon gespeichert.
- **Farbmarkierung**: Über den Punkt ● im Kopf einer Gruppe wählt jeder für sich eine von 9 Farben
  (rot, orange, gelb, grün, türkis, blau, violett, pink, grau) oder „keine“. Die Gruppe bekommt
  einen farbigen Rand und eine leichte Tönung (passend für hellen und dunklen Modus). Gespeichert
  im Cookie `startseite_colors` (10 Jahre, nur dieser Browser) – andere sehen ihre eigenen Farben.
- **nmap-Scans**: Kollegen legen über die SMB-Freigabe `\\<container>\nmap` beliebige Ordner an
  und speichern dort nmap-Ergebnisse als XML (`nmap -oX datei.xml …`). Die Seite zeigt die
  Ordner als Baum und jeden Scan aufbereitet an:
  - Kopf mit Start, Dauer, erreichbaren Hosts, offenen Ports, nmap-Aufruf
  - Host-Tabelle (IP, Hostname, MAC/Hersteller, OS-Vermutung, offene Ports), sortierbar und filterbar,
    je Host aufklappbar mit allen Ports, Diensten/Versionen, NSE-Skriptausgaben, Traceroute
  - **Suche** über alle Scans: Port (`3389`), Netz (`192.168.10.0/24`), IP-Anfang (`10.0.5.`)
    oder Text (Hostname, Hersteller, Dienst, Produkt); optional nur der neueste Scan je Ordner
  - **Vergleich** zweier Scans: neue/verschwundene Hosts, neu geöffnete/geschlossene Ports, geänderte Dienste
  - Download der Original-XML, Druckansicht
  - abgebrochene Scans (Datei ohne `</nmaprun>`) werden bis zum letzten vollständigen Host angezeigt
- **Projekttracker** (`/projekte`): eine Tabelle mit Kunde, Projekt, zugewiesen, Datum und Status.
  Lesen darf jeder, anlegen/ändern/löschen (✎, Doppelklick auf die Zeile, ⧉ = als Vorlage für ein neues
  Projekt desselben Kunden) nur im Bearbeiten-Modus. Status: Vorschläge *offen, in Arbeit, wartet, erledigt,
  abgebrochen* oder ein eigener Wert (taucht danach in Vorschlag und Filter auf). Suche über alle Spalten
  (`/` springt ins Suchfeld), darunter je Spalte ein Filter: Kunde/Projekt/Zugewiesen als Text, Datum von–bis,
  Status als Auswahl inkl. „nicht erledigt“ (alles außer erledigt/abgebrochen). Spaltenköpfe sortieren.
  Suche, Filter und Sortierung stehen in der Adresse – so lässt sich eine gefilterte Ansicht als Link
  weitergeben. **CSV-Export** (Semikolon, öffnet sich in Excel direkt). Gespeichert in derselben SQLite-Datenbank
  wie die Links.
- **Syslog-Dateien**: In der Ablage (`\\<container>\nmap`, beliebige Ordner) erkennt die Seite neben den
  nmap-XML auch Dateien von rsyslog: `*.log` und rotierte Fassungen `*.log-20261201.gz`, `*.log20261201.gz`,
  `*.log.1`, `*.log.1.gz`. Sie stehen im Ordner unter „Syslog-Dateien“ (gz = rotiert, „aktuell“ = ungepackt).
  Der Viewer zerlegt die Zeilen (`RSYSLOG_FileFormat` mit ISO-Zeit, `RSYSLOG_TraditionalFileFormat`,
  RFC 5424, optional mit `<PRI>`) in Zeit, Host, Programm und Meldung; Unbekanntes wird unverändert gezeigt.
  - Suche: alle Wörter müssen vorkommen, `-wort` schließt aus, `"mehrere Wörter"` als Ganzes
  - Filter Host und Programm (Auswahl aus der Datei, Klick auf Host/Programm in einer Zeile filtert ebenfalls),
    Stufe Fehler/Warnung – aus `<PRI>`, wenn die rsyslog-Vorlage sie schreibt, sonst an Stichworten
    (error, failed, denied, warning, timeout …) erkannt und rot/gelb markiert
  - 200/1000/5000 Zeilen, neueste oder älteste oben, „Ältere Zeilen“ blättert zurück, „live“ lädt
    ungepackte Dateien alle 10 s neu; Wechsel zu anderen Log-Dateien des Ordners, Download
  - gelesen wird bei jedem Aufruf die ganze Datei (gz beim Lesen entpackt), höchstens 256 MB – bei größeren
    ungepackten Dateien das Ende, bei gz der Anfang (mit Hinweis). Richtwert: 1 Mio. Zeilen ≈ 2–12 s je nach Filter.
    Latin-1-Zeilen älterer Geräte werden erkannt, beschädigte gz-Dateien bis zur Fehlerstelle angezeigt.
- **Automatische Scans** (Einstellungen, nur mit Passwort): Scan-Aufträge mit Name, Ziel (leer = eigenes
  Netz des Containers, sonst Netze/IPs/Hostnamen, höchstens /16), Profil, Intervall (1–168 h) und Zielordner
  (Standard `Automatisch/<Name>`). Profile – bewusst keine freien nmap-Optionen:
  - *Schnell*: `-sn` (nur Hosts finden)
  - *Standard*: `-sS -sV --version-light` (1000 häufigste Ports + Dienste)
  - *Ausführlich*: zusätzlich `-O --osscan-limit --script=default`

  Die Scans laufen im eigenen systemd-Dienst `startseite-scan` (Timer jede Minute, „Jetzt scannen“ sofort über
  eine Path-Unit) als Benutzer `startseite` mit nur `CAP_NET_RAW`/`CAP_NET_ADMIN`; die Weboberfläche selbst hat
  kein Schreibrecht auf die Scans. Ergebnisse erscheinen erst nach Abschluss im Ordner (`JJJJ-MM-TT_HHMM_<ziel>.xml`).
  Ein Auftrag wird nach 3 h abgebrochen. Liste zeigt letzten Lauf (Hosts/Ports, Fehler) und nächsten Termin.
- **Housekeeper**: „höchstens N Scans je Ordner“ (0 = aus, Standard) – gilt für **alle** Ordner der Freigabe,
  auch für von Kollegen abgelegte Scans (Syslog-Dateien fasst er nicht an); die ältesten (nach Scan-Datum im XML) werden gelöscht. Läuft stündlich
  und nach jedem automatischen Scan.

Die Seite läuft **nur per HTTP** (Port 80). HTTPS-Anfragen (Port 443) werden per `301` auf HTTP
umgeleitet. Dafür braucht nginx ein Zertifikat: es wird beim ersten Start **selbstsigniert erzeugt**
(Browser zeigen deshalb vor der Umleitung einmal eine Zertifikatswarnung). Kein HSTS.

Die XML wird auf dem Server in HTML umgewandelt – das in nmap-Dateien verlinkte `nmap.xsl`
funktioniert in aktuellen Browsern nicht mehr zuverlässig (XSLT wird aus den Browsern entfernt).

## Aufbau

```
Browser ──http:80──▶ nginx ──▶ startseite (Python/FastAPI, 127.0.0.1:8080)
        ──https:443─▶ nginx ──301 ▶ http://…                │
                                                            ├─ /var/lib/startseite  (SQLite: Links/Gruppen, Einstellungen)
Kollegen ──SMB 445──▶ smbd ──▶ /srv/nmap  ◀── nur lesend ───┤
                                       NTP-Server ◀─UDP 123─┘  (Uhrzeit, alle 15 min)
                                      Tankerkönig ◀─HTTPS──┘  (Kraftstoffpreise, optional)
```

| Pfad | Inhalt |
|------|--------|
| `/opt/startseite` | Programm |
| `/var/lib/startseite/startseite.db` | Links und Gruppen |
| `/var/lib/startseite/secrets.json` | Passwort-Hash (scrypt), Sitzungsschlüssel, Tankerkönig-Key |
| `/var/lib/startseite/settings.json` | Einstellungen (NTP-Server, Hintergrundbild, Abdunkeln, Tankstellen) |
| `/var/lib/startseite/background-*.jpg/png/webp` | Hintergrundbild |
| `/srv/nmap` | SMB-Freigabe `nmap` mit den Scans |
| `/etc/startseite/tls/` | selbstsigniertes Zertifikat für die 443-Umleitung |

## Installation auf Proxmox VE (ein Befehl)

In der Shell des Proxmox-Hosts (als root, getestet mit Proxmox VE 9):

```sh
bash -c "$(curl -fsSL https://raw.githubusercontent.com/peterhagelhof7-cmd/startseite/main/pve-install.sh)"
```

Der Assistent fragt nacheinander ab:

1. Container-ID (nächste freie vorgeschlagen) und Hostname
2. Speicher für Laufwerk und Debian-Vorlage, Ressourcen (Standard: 1 Kern, 512 MB RAM, 8 GB)
3. Netzwerk: Bridge, optional VLAN, DHCP oder feste IP mit Gateway, DNS-Server und Suchdomäne
4. Passwort für den Bearbeiten-Modus der Linkseite
5. Passwort für den SMB-Benutzer `scan` (leer = nur Gast-Zugriff)
6. Automatische Updates: Debian-Sicherheitsupdates und/oder startseite-Updates aus GitHub-Releases
7. Zusammenfassung zum Prüfen – erst danach wird etwas angelegt

Dann wird ein unprivilegierter Debian-13-Container angelegt (Autostart an, Tag `startseite`),
die startseite darin installiert und am Ende Adresse und SMB-Pfad angezeigt. Passwörter werden
als nur für root lesbare Datei in den Container übergeben und dort nach dem Setzen gelöscht.

Zum Testen ohne GitHub: `STARTSEITE_SRC=/root/startseite.tgz bash pve-install.sh`
(Archiv z. B. per `git archive --format=tar.gz --prefix=startseite/ HEAD -o startseite.tgz`).

## Updates

- `startseite-update` im Container holt das neueste GitHub-Release und installiert es
  (`--check` = nur prüfen, `--force` = neu installieren). Links, Passwörter und Scans bleiben erhalten.
- Automatisch: `startseite-update.timer` (nachts 03:30), ein-/ausschalten mit
  `systemctl enable --now startseite-update.timer` bzw. `systemctl disable --now startseite-update.timer`.
- Debian-Sicherheitsupdates über `unattended-upgrades` (`/etc/apt/apt.conf.d/20auto-upgrades`).

## Manuelle Installation / Update (im Container, als root)

```sh
# vom Arbeitsplatz aus Quellen in den Container kopieren
tar -czf - startseite deploy | ssh root@<container> 'mkdir -p /root/startseite-src && tar -xzf - -C /root/startseite-src'
# im Container
WEB_PW='…' SMB_PW='…' sh /root/startseite-src/deploy/install.sh
```

- `WEB_PW` – Passwort für den Bearbeiten-Modus (mind. 6 Zeichen). Später ändern: `startseite-passwort`
- `SMB_PW` – Passwort des gemeinsamen SMB-Benutzers `scan`
- `AUTO_UPDATE=yes|no`, `OS_UPDATES=yes|no` – automatische Updates (siehe oben)

Ohne die Variablen bleiben vorhandene Passwörter erhalten – so läuft auch ein Update.
Links, Passwort und Scans bleiben beim Update erhalten.

## SMB-Freigabe

`\\<container>\nmap` – jeder darf alles (lesen, schreiben, Ordner anlegen, löschen).

- **Gast** (ohne Passwort) funktioniert z. B. unter Linux und älteren Windows-Versionen.
- **Windows 11** blockiert Gast-Zugriffe auf SMB standardmäßig (und verlangt SMB-Signierung).
  Dort mit Benutzer `scan` und dem `SMB_PW` anmelden.

Die Ordnerstruktur ist frei, z. B. `Kunde/Standort/2026-11-23_lan.xml`. Angezeigt werden nur
`.xml`-Dateien; Dateien und Ordner, die mit `.` beginnen, werden ausgeblendet.

## Lokal entwickeln

```sh
python -m venv venv && venv/bin/pip install fastapi uvicorn jinja2 itsdangerous defusedxml
STARTSEITE_DATA_DIR=./data STARTSEITE_SCAN_DIR=./scans venv/bin/python -m startseite.main --set-password geheim123
STARTSEITE_DATA_DIR=./data STARTSEITE_SCAN_DIR=./scans venv/bin/python -m startseite.main --port 8080
```

## Sicherheit

- Bearbeiten nur nach Anmeldung (scrypt-Hash, Sitzungs-Cookie `SameSite=Strict`, 8 h gültig);
  ändernde Anfragen brauchen zusätzlich den Header `X-Requested-With`. Nach 5 Fehlversuchen 60 s Sperre je IP.
- Links mit `javascript:`/`data:` werden abgelehnt.
- XML wird mit `defusedxml` gelesen (kein XXE, keine Entity-Expansion); Pfade werden auf `/srv/nmap`
  begrenzt, Dateien über 64 MB nicht eingelesen.
- Der Dienst läuft als eigener Benutzer ohne Schreibrecht auf die Scans (systemd `ProtectSystem=strict`).
- Die Seite selbst ist per HTTP unverschlüsselt – das Bearbeiten-Passwort geht im LAN im Klartext über
  die Leitung. Für ein vertrauenswürdiges internes Netz gedacht.

## Lizenz

[GNU General Public License v3.0](LICENSE) (GPL-3.0): nutzen, ändern und weitergeben erlaubt;
wer eine veränderte Version weitergibt, muss deren Quellcode ebenfalls unter der GPL-3.0 bereitstellen.

### Verwendete Software

Das Repo enthält nur den Code der startseite. Die folgenden Programme werden bei der Installation aus den
Debian-Paketquellen installiert (nicht mitgeliefert) und stehen unter ihren eigenen Lizenzen:

| Software | Zweck | Lizenz |
|----------|-------|--------|
| [nmap](https://nmap.org) | automatische Scans (wird aufgerufen, Ausgabe ausgewertet) | [Nmap Public Source License](https://nmap.org/npsl/) |
| [nginx](https://nginx.org) | Webserver, HTTPS→HTTP-Umleitung | BSD-2-Clause |
| [Samba](https://www.samba.org) | SMB-Freigabe für die Scans | GPL-3.0 |
| [FastAPI](https://fastapi.tiangolo.com) | Web-Framework | MIT |
| [Uvicorn](https://www.uvicorn.org) | Python-Webserver | BSD-3-Clause |
| [Jinja2](https://jinja.palletsprojects.com), [itsdangerous](https://itsdangerous.palletsprojects.com) | Vorlagen, Sitzungs-Cookies | BSD-3-Clause |
| [defusedxml](https://github.com/tiran/defusedxml) | sicheres Einlesen der nmap-XML | PSF-2.0 |
| [OpenSSL](https://www.openssl.org) | selbstsigniertes Zertifikat | Apache-2.0 |

Hinweis zu nmap: Die NPSL zählt Programme, die nmap ausführen und dessen Ergebnisse auswerten, zu den
abgeleiteten Werken. Für die startseite als Open-Source-Projekt unter GPL-3.0, die nmap nicht mitliefert,
ist das unproblematisch; wer die startseite zusammen mit nmap in ein proprietäres oder kommerzielles
Produkt einbauen will, sollte die NPSL prüfen. Die nmap-XML-Dateien selbst werden nur gelesen und angezeigt.
