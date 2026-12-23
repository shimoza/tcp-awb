"""The second blind pack of the wipe mode: 50 cases in the shape of the material a customer sends.

Written on 2026-12-23 by a fresh writer without a view of the rules of the anonymiser or of the first blind pack.
Every name is invented and comes by reference from tests/fixtures.py (the BLIND2_ block), never literally.
Each case names the values that must be unreadable in the copy and the terms that must stay readable.
Five cases are harmless controls with no name at all (values = []).
"""
from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402


def _asc(s: str) -> str:
    """A name the way a login or a host name writes it: ae, oe, ue, ss and no other marks."""
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss"),
                 ("ł", "l"), ("Ł", "L")):
        s = s.replace(a, b)
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def _low(s: str) -> str:
    return _asc(s).lower().replace(" ", "")


# short keys -> names. F first name, L surname, P full name, FU and LU in capitals, A the surname of a login,
# U first.last, V the initial and the surname; B brand (BL lower, BU upper), C company, D domain, ACR abbreviation;
# T town (TL lower, TU upper), S street; R... the Russian ones (RN patronymic, RX and RU the Latin login forms)
N: dict[str, str] = {}
for _i, (_f, _l) in enumerate(zip(fx.BLIND2_FIRSTS, fx.BLIND2_LASTS)):
    N["F%d" % _i] = _f
    N["L%d" % _i] = _l
    N["P%d" % _i] = _f + " " + _l
    N["FU%d" % _i] = _f.upper()
    N["LU%d" % _i] = _l.upper()
    N["A%d" % _i] = _low(_l)
    N["U%d" % _i] = _low(_f) + "." + _low(_l)
    N["V%d" % _i] = _low(_f)[0] + _low(_l)
for _i, _b in enumerate(fx.BLIND2_BRANDS):
    N["B%d" % _i] = _b
    N["BL%d" % _i] = _b.lower()
    N["BU%d" % _i] = _b.upper()
    N["C%d" % _i] = fx.BLIND2_COMPANIES[_i]
    N["ACR%d" % _i] = fx.BLIND2_ACRONYMS[_i]
for _i, _d in enumerate(fx.BLIND2_DOMAINS):
    N["D%d" % _i] = _d
for _i, _t in enumerate(fx.BLIND2_PLACES):
    N["T%d" % _i] = _t
    N["TL%d" % _i] = _low(_t)
    N["TU%d" % _i] = _low(_t).upper()
for _i, _s in enumerate(fx.BLIND2_STREETS):
    N["S%d" % _i] = _s
for _i, _l in enumerate(fx.BLIND2_CYRILLIC_LASTS):
    N["RF%d" % _i] = fx.BLIND2_CYRILLIC_FIRSTS[_i]
    N["RN%d" % _i] = fx.BLIND2_CYRILLIC_PATRONYMICS[_i]
    N["RL%d" % _i] = _l
    N["RLU%d" % _i] = _l.upper()
    N["RX%d" % _i] = fx.BLIND2_CYRILLIC_LASTS_LATIN[_i]
    N["RU%d" % _i] = fx.BLIND2_CYRILLIC_FIRSTS_LATIN[_i][0] + "." + fx.BLIND2_CYRILLIC_LASTS_LATIN[_i]
# the stems of the two surnames that decline like adjectives or lose their ending
N["RL3S"] = fx.BLIND2_CYRILLIC_LASTS[3][:-1]
N["RL4S"] = fx.BLIND2_CYRILLIC_LASTS[4][:-2]
for _i, _b in enumerate(fx.BLIND2_CYRILLIC_BRANDS):
    N["RB%d" % _i] = _b
    N["RBL%d" % _i] = fx.BLIND2_CYRILLIC_BRANDS_LATIN[_i]
    N["RBU%d" % _i] = fx.BLIND2_CYRILLIC_BRANDS_LATIN[_i].upper()
for _i, _c in enumerate(fx.BLIND2_CYRILLIC_COMPANIES):
    N["RC%d" % _i] = _c
for _i, _t in enumerate(fx.BLIND2_CYRILLIC_PLACES):
    N["RT%d" % _i] = _t
    N["RTL%d" % _i] = fx.BLIND2_CYRILLIC_PLACES_LATIN[_i]
    N["RTU%d" % _i] = fx.BLIND2_CYRILLIC_PLACES_LATIN[_i].upper()
N["RS0"] = fx.BLIND2_CYRILLIC_STREET
N["PROFILES"] = "D:" + chr(92) + "Users"   # built here: the gate reads a literal home path as one

CASES: list[dict] = []
META: dict[str, tuple[str, str]] = {}


def case(cid, kind, lang, carrier, filename, text, values, keep):
    """Add one case: the text, the values and the keep terms are templates over N."""
    body = text.lstrip("\n").format(**N)

    def build(inbox: Path, _name=filename, _body=body) -> Path:
        path = Path(inbox) / _name
        path.write_text(_body, encoding="utf-8")
        return path

    CASES.append({"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values],
                  "keep": [k.format(**N) for k in keep], "build": build})
    META[cid] = (kind, lang)


# ---------------------------------------------------------------------------------------------------------------
# mails
# ---------------------------------------------------------------------------------------------------------------

case("mail-de-signature", "mail", "de", "German mail with a full signature block", "rueckfragen-angebot.eml", """
Von: {P0} <{U0}@{D0}>
An: presales@cloud-anbieter.example
Cc: {P1} <{U1}@{D0}>
Betreff: AW: Sizing für die SAP-Migration, Rückfragen zum Angebot
Datum: Di, 10.11.2026 08:42

Guten Morgen,

vielen Dank für die Unterlagen. Ich habe das Sizing mit Frau {L1} aus dem Einkauf durchgesehen, uns fehlen noch drei Punkte:

1. Die Datenbank läuft heute auf SAP HANA 2.0 mit 768 GB Arbeitsspeicher. Reicht dafür der angebotene Flavor oder brauchen wir Bare Metal?
2. Der Lastverteiler vor dem Webdispatcher soll bleiben. Geht das mit dem Elastic Load Balancer und festen IP-Adressen?
3. Bitte die Kosten für das Backup getrennt ausweisen, die Geschäftsführung fragt danach.

Den Termin am Donnerstag um 14 Uhr können wir halten. Herr {L4} vom Betrieb kommt dazu, er kennt die Schnittstellen zur Fertigung in {T0} am besten.

Mit freundlichen Grüßen
{P0}
Leiter IT-Infrastruktur

{C0}
{S0} 14, 97999 {T0}
Tel. +49 9999 555-0142
{U0}@{D0}
Geschäftsleitung: Dr. {P3}
Amtsgericht {T0}, HRB 99142
""", ["{P0}", "{U0}", "{BL0}", "{P1}", "{U1}", "{L1}", "{L4}", "{T0}", "{C0}", "{S0}", "{P3}"],
     ["Sizing", "Arbeitsspeicher", "Lastverteiler", "Webdispatcher", "Elastic Load Balancer", "Einkauf",
      "Geschäftsführung", "Amtsgericht"])

case("mail-en-quoted-reply", "mail", "en", "English reply with inline answers in a quoted mail", "re-open-points.txt", """
From: {P8} <{V8}@{D1}>
Sent: 03 December 2026 16:05
To: Cloud Presales
Subject: RE: Landing zone workshop - open points

Hi team,

answers inline below. {F9} is out until Monday, so please keep me in the loop for anything urgent on the Direct Connect order.

Cheers
{F8}

{P8} | Head of Platform Engineering | {C1}
{S3} 7, {T3} | m: +44 7700 900142

> On 2 Dec 2026, at 11:20, Cloud Presales wrote:
>
> Hello Mr {L8},
>
> thank you for the call. Three open points from our side:
> 1) Who signs off the network design? You mentioned {P9}.
[{F8[0]}{L8[0]}] Correct, {L9} owns the design authority. Her deputy is {P10} from Security.
> 2) Which Active Directory forest do the workloads join?
[{F8[0]}{L8[0]}] The production forest, corp.{D1}. Domain controllers sit in {T3} and in the Azure tenant.
> 3) Do you need the Kubernetes clusters in both availability zones from day one?
[{F8[0]}{L8[0]}] Yes. Finance will not accept a single zone for the Oracle database either.
>
> Kind regards
> Cloud Presales
""", ["{P8}", "{V8}", "{BL1}", "{C1}", "{S3}", "{T3}", "{L8}", "{P9}", "{L9}", "{P10}", "{F8}", "{F9}"],
     ["Landing zone", "Direct Connect", "Platform Engineering", "Active Directory", "Kubernetes", "Finance",
      "Security", "availability zones"])

case("mail-ru-signature", "mail", "ru", "Russian mail with initials, a declined surname and a signature",
     "vopros-po-predlozheniyu.eml", """
От: {RF0} {RL0} <{RU0}@{D9}>
Кому: Отдел облачных решений
Тема: Перенос 1С и файлового сервера, вопросы по коммерческому предложению
Дата: 17.11.2026 10:15

Добрый день!

Получили ваше коммерческое предложение, спасибо. Вчера обсудили его с финансовым директором {RF1[0]}. {RN1[0]}. {RL1}, есть несколько вопросов.

1. Сервер 1С:Предприятие сейчас работает на Windows Server 2019 с Microsoft SQL Server. Нужна ли новая лицензия при переносе в облако?
2. Файловый сервер занимает 4,2 ТБ. Какой канал нужен, чтобы перенести данные за выходные?
3. Резервное копирование делает Veeam. Можно ли оставить его и писать копии в объектное хранилище?

Доступ к стенду прошу открыть для {RL2}а (администратор сети) и для меня. Договор со стороны заказчика подписывает генеральный директор, {RL4} {RF4} {RN4}.

С уважением,
{RF0} {RL0}
Начальник отдела информационных технологий
{RC0}
г. {RT0}, ул. {RS0}, д. 18, офис 402
тел. +7 (999) 555-01-42
{RU0}@{D9}
""", ["{RF0} {RL0}", "{RU0}", "{RBL0}", "{RL1}", "{RL2}", "{RL4} {RF4} {RN4}", "{RB0}", "{RT0}", "{RS0}"],
     ["Предприятие", "лицензия", "Файловый сервер", "Резервное копирование", "объектное хранилище",
      "Начальник отдела", "генеральный директор", "Veeam"])

case("mail-fwd-chain", "mail", "mixed", "forward chain, English on top of two German mails, Surname, Firstname",
     "fw-wg-freischaltung.eml", """
From: {P11} <{U11}@{D3}>
To: cloud-presales@anbieter.example
Subject: FW: WG: Firewall-Freischaltung für Migrationstool / firewall clearance

Hello,

forwarding the thread below, see the answer of our network colleague in {T4}. Short version: the ports are open since Tuesday, only the proxy exception is missing. {F13} will do it tomorrow.

Best regards
{P11}
Cloud Programme Manager, {C3}

-----Original Message-----
From: {L14}, {F14} <{U14}@{D3}>
Sent: Mittwoch, 25. November 2026 17:31
To: {L11}, {F11}; {L13}, {F13}
Subject: WG: Firewall-Freischaltung für Migrationstool

Hallo zusammen,

die Regel ist aktiv. Quelle ist das Migrationsnetz 10.44.8.0/24, Ziel der Agent auf Port 8443 und 22. Den Proxy macht {F13}, ich habe dafür keinen Zugriff mehr.

Gruß
{F14}

-----Ursprüngliche Nachricht-----
Von: {P5} <{V5}@{D5}>
Gesendet: Dienstag, 24. November 2026 09:12
An: {L14}, {F14}
Betreff: Firewall-Freischaltung für Migrationstool

Hallo Herr {L14},

für die Übertragung der virtuellen Maschinen braucht unser Werkzeug ausgehend HTTPS zum Objektspeicher und SSH zu den Zielsystemen. Können Sie das bis Donnerstag einrichten?

Viele Grüße
{P5}
Senior Consultant, {C5}
""", ["{P11}", "{U11}", "{BL3}", "{T4}", "{C3}", "{L14}, {F14}", "{U14}", "{L11}, {F11}", "{L13}, {F13}", "{L14}",
      "{F13}", "{P5}", "{V5}", "{BL5}", "{C5}"],
     ["Firewall-Freischaltung", "Migrationstool", "Migrationsnetz", "Objektspeicher", "Zielsystemen", "Proxy",
      "Programme Manager", "Senior Consultant"])

case("mail-de-out-of-office", "mail", "de", "German out-of-office note that names three deputies",
     "automatische-antwort.txt", """
Automatische Antwort: Angebot Cloud-Arbeitsplätze

Sehr geehrte Damen und Herren,

vielen Dank für Ihre Nachricht. Ich bin vom 21.12.2026 bis einschließlich 08.01.2027 nicht im Büro und lese meine E-Mails in dieser Zeit nicht. Ihre Nachricht wird nicht weitergeleitet.

In dringenden Fällen wenden Sie sich bitte an meine Vertretung:

- Fragen zum Rechenzentrumsumzug und zur Netzwerktechnik: Herr {P2}, Telefon -218, {U2}@{D2}
- Fragen zu Verträgen und Bestellungen: Frau {L24} aus der Beschaffung, {V24}@{D2}
- Störungen der Telefonanlage oder des Klinikinformationssystems: bitte direkt an den Service Desk, Telefon -110, die Rufbereitschaft übernimmt bis Neujahr Herr {L7}

Ich wünsche Ihnen frohe Weihnachten und einen guten Rutsch.

Mit freundlichen Grüßen
i. A. {P6}
Teamleiterin Systembetrieb
{C2}
Standort {T1}, {S1} 3
""", ["{P2}", "{U2}", "{BL2}", "{L24}", "{V24}", "{L7}", "{P6}", "{C2}", "{T1}", "{S1}"],
     ["Rechenzentrumsumzug", "Netzwerktechnik", "Vertretung", "Beschaffung", "Telefonanlage", "Service Desk",
      "Rufbereitschaft", "Weihnachten"])

case("mail-de-invitation", "mail", "de", "German calendar invitation with attendee lists and an agenda",
     "einladung-workshop.eml", """
Betreff: Einladung: Workshop Zielarchitektur und Netzwerkanbindung
Wann: Mittwoch, 13. Januar 2027 09:30-12:30 (MEZ)
Wo: {C6}, Verwaltungsgebäude, Raum 2.14, {S2} 21, {T2}; alternativ Microsoft Teams
Organisator: {P26}
Erforderliche Teilnehmer: {P22} <{U22}@{D6}>; {L23}, {F23} <{U23}@{D6}>; {P5} <{V5}@{D5}>
Optionale Teilnehmer: Betriebsrat; Datenschutzbeauftragter

Hallo zusammen,

wie besprochen lade ich zum Workshop ein. Agenda:

09:30  Begrüßung und Ziele (Hr. {L26})
09:45  Ist-Aufnahme Rechenzentrum {T2}: VMware-Cluster, Speicher, Sicherung (Fr. {L22})
10:30  Zielarchitektur in der Cloud, Vorschlag von {B5}
11:30  Netzwerkanbindung der Lager {T2} und {T5} über MPLS oder IPsec
12:15  Nächste Schritte, Aufgabenverteilung

Bitte bringt die aktuellen Lizenznachweise für Windows Server und die Liste der Schnittstellen zum Warenwirtschaftssystem mit. Parkplätze gibt es hinter der Halle 3, am Empfang nach Frau {L22} fragen.

Viele Grüße
{F26} {L26}

________________________________________
Microsoft Teams-Besprechung
Besprechungs-ID: 399 555 014 27
""", ["{P26}", "{L26}", "{P22}", "{U22}", "{BL6}", "{L23}, {F23}", "{U23}", "{P5}", "{V5}", "{BL5}", "{B5}", "{C6}",
      "{S2}", "{T2}", "{T5}", "{L22}"],
     ["Zielarchitektur", "Netzwerkanbindung", "Verwaltungsgebäude", "Betriebsrat", "Datenschutzbeauftragter",
      "Rechenzentrum", "Lizenznachweise", "Warenwirtschaftssystem"])

case("mail-ru-quoted-reply", "mail", "ru", "Russian reply above a quoted mail, a login and a declined surname",
     "re-dostup-vpn.txt", """
Тема: Re: Доступ по VPN для подрядчика

{RF2}, добрый день.

Учётную запись создал, логин {RU3}, пароль передам по телефону. Группа в Active Directory называется VPN-Contractors, сертификат действует до 31 марта. Маршрут до подсети 10.60.12.0/24 добавлен на межсетевом экране, проверьте, пожалуйста, со своей стороны.

Вторую учётную запись, для {RL4S}ого, пока не делаю: нет заявки от его руководителя.

--
С уважением,
{RL0} {RF0} {RN0}
ведущий системный администратор
{RC0}, площадка {RT1}
внутр. 2-14

10.12.2026 14:02, {RF2} {RL2} пишет:
> Коллеги, добрый день!
> Наш инженер {RF3} {RL3} с понедельника начинает работы по переносу почтового сервера. Ей нужен доступ по VPN к серверам Exchange и к системе мониторинга Zabbix.
> Позже подключится ещё {RF4} {RL4}, заявку пришлю отдельно.
> Спасибо!
> {RF2} {RL2}
> руководитель проектов, {RC1}
""", ["{RF2}", "{RU3}", "{RL4S}ого", "{RL0} {RF0} {RN0}", "{RB0}", "{RT1}", "{RF2} {RL2}", "{RF3} {RL3}",
      "{RF4} {RL4}", "{RB1}"],
     ["Учётную запись", "сертификат", "межсетевом экране", "почтового сервера", "системный администратор",
      "руководитель проектов", "Zabbix", "Exchange"])

# ---------------------------------------------------------------------------------------------------------------
# tickets
# ---------------------------------------------------------------------------------------------------------------

case("ticket-en-incident", "ticket", "en", "incident export with field lines and dated work notes",
     "inc0041877.txt", """
Number: INC0041877
Opened: 2026-11-30 07:52:11
Opened by: {P21} ({V21})
Caller: {P20}
Location: {T3} Distribution Centre
Company: {C4}
Assignment group: Network Operations
Assigned to: {P25}
Priority: 2 - High
State: In Progress
Short description: Site-to-site VPN to cloud VPC flapping every 20 minutes
Configuration item: {BL4}-{TL3}-fw01

Description:
Since the weekend change the IPsec tunnel between the {T3} firewall and the cloud VPN gateway drops and re-establishes. Warehouse scanners lose the session to the SAP EWM application servers. Caller reports about 40 handheld devices affected in the morning shift.

Work notes:
2026-11-30 08:10:02 - {P21} (Work notes)
Checked the gateway logs. Phase 2 rekey fails, proposal mismatch on PFS group. Asked {F25} to compare the IKE policy.

2026-11-30 09:34:47 - {P25} (Work notes)
Policy on our side is AES-256, SHA-256, DH group 14. Cloud side shows group 21. Mr {L20} confirmed that nobody changed the scanners. Will align in the maintenance window tonight, approval from the Change Advisory Board requested.

2026-11-30 09:41:13 - System (Additional comments)
Email sent to caller {U20}@{D4}
""", ["{P21}", "{V21}", "{P20}", "{L20}", "{U20}", "{T3}", "{C4}", "{BL4}", "{P25}", "{F25}"],
     ["Assignment group", "Network Operations", "Distribution Centre", "Short description", "Configuration item",
      "Warehouse", "Change Advisory Board", "proposal mismatch"])

case("ticket-de-comments", "ticket", "de", "German issue export, comments with @mentions of logins",
     "cloud-482.txt", """
[CLOUD-482] Testmigration Archivserver schlägt fehl: Zieldatenträger zu klein
Typ: Fehler    Status: In Arbeit    Priorität: Hoch
Projekt: Cloud-Migration Welle 2
Autor: {P4}
Bearbeiter: {P5}
Beobachter: {P1}, {P0}
Komponente: Speicher
Erstellt: 02.12.2026 11:04    Aktualisiert: 04.12.2026 16:40

Beschreibung
Die Testmigration des Archivservers ({BL0}-arc02) bricht nach 61 % ab. Im Protokoll steht "target volume too small". Quelle sind 3 Datenträger mit zusammen 5,4 TB, im Ziel wurden nur 4 TB angelegt.

Kommentare

{P5} - 02.12.2026 13:20
@{U4} die Vorlage nimmt die belegte Größe, nicht die zugewiesene. Ich lege den Datenträger neu an. Brauche dafür ein Wartungsfenster.

{P4} - 02.12.2026 15:02
Wartungsfenster geht Donnerstag ab 18 Uhr. @{U1} bitte die Fachabteilung informieren, das Archiv ist dann nur lesend.

{P1} - 03.12.2026 08:15
Ist informiert. Herr {L0} möchte vorher noch wissen, ob die Prüfsummen nach der Übertragung verglichen werden.

{P5} - 04.12.2026 16:40
Ja, der Abgleich läuft automatisch. Zweiter Versuch gestartet, Stand 38 %. @{U4} @{U1}
""", ["{P4}", "{P5}", "{P1}", "{P0}", "{L0}", "{U4}", "{U1}", "{BL0}"],
     ["Testmigration", "Archivserver", "Zieldatenträger", "Bearbeiter", "Beobachter", "Wartungsfenster",
      "Fachabteilung", "Prüfsummen"])

case("ticket-ru-helpdesk", "ticket", "ru", "Russian help desk request, surnames with initials and in case forms",
     "zayavka-3417.txt", """
Заявка № 2026-11-3417
Статус: В работе
Приоритет: Высокий
Категория: Инфраструктура / Виртуализация
Инициатор: {RL3} {RF3} {RN3}, отдел логистики
Исполнитель: {RL0} {RF0[0]}.{RN0[0]}.
Площадка: склад {RT1}
Создана: 24.11.2026 09:18

Описание:
После обновления гипервизора VMware ESXi на втором узле кластера не запускается виртуальная машина с базой данных PostgreSQL складской системы. Ошибка: "Failed to lock the file". Отгрузка со склада остановлена.

Журнал работ:
24.11.2026 09:40 {RL0} {RF0[0]}.{RN0[0]}.: Проверил хранилище, том подключён. Блокировку держит первый узел. Нужно согласование на перезагрузку.
24.11.2026 10:05 {RL3} {RF3[0]}.{RN3[0]}.: Согласовано с начальником склада {RL2}ым. Перезагрузку можно делать до 11:00.
24.11.2026 10:52 {RL0} {RF0[0]}.{RN0[0]}.: Узел перезагружен, машина запущена. Попросил {RL3S}у проверить печать накладных.
24.11.2026 11:20 {RL3} {RF3[0]}.{RN3[0]}.: Печать работает. Заявку можно закрывать.

Комментарий руководителя ({RF1} {RL1}): прошу до пятницы подготовить отчёт о причинах и передать его {RL0}у.
""", ["{RL3} {RF3} {RN3}", "{RL3}", "{RL0}", "{RL2}ым", "{RL3S}у", "{RF1} {RL1}", "{RL0}у", "{RT1}"],
     ["Инициатор", "Исполнитель", "Площадка", "Виртуализация", "гипервизора", "хранилище", "Журнал работ",
      "Отгрузка"])

case("ticket-mixed-json", "ticket", "mixed", "JSON export of a change request, German and English comment bodies",
     "ops-2291.json", """
{{
  "key": "OPS-2291",
  "type": "Change Request",
  "summary": "DNS-Umstellung für das Kundenportal auf die Cloud-Zone",
  "status": "Waiting for approval",
  "reporter": {{"displayName": "{P15}", "name": "{V15}", "emailAddress": "{U15}@{D7}"}},
  "assignee": {{"displayName": "{L16}, {F16}", "name": "{V16}"}},
  "labels": ["dns", "cutover", "kundenportal"],
  "customfield_10201": "portal.{D7}",
  "customfield_10202": "ns1.{BL7}-dns.example",
  "description": "Der A-Record von portal.{D7} zeigt heute auf den Reverse Proxy im Rechenzentrum {T5}. Zum Cutover am 12.12. wird er auf den Elastic Load Balancer umgestellt. TTL vorher auf 300 Sekunden senken.",
  "comments": [
    {{"author": "{V16}", "created": "2026-12-07T09:14:00+0100", "body": "TTL ist gesenkt. [~{V15}] please confirm the rollback plan, I need it for the CAB."}},
    {{"author": "{V15}", "created": "2026-12-07T10:02:00+0100", "body": "Rollback: alten Record wieder eintragen, dauert 5 Minuten. Freigabe von Herrn {L18} liegt vor, {F19} from the Service Desk is informed."}},
    {{"author": "{V18}", "created": "2026-12-07T10:30:00+0100", "body": "Approved. Bitte das Monitoring während der Umstellung im Auge behalten."}}
  ]
}}
""", ["{P15}", "{V15}", "{U15}", "{BL7}", "{L16}, {F16}", "{V16}", "{T5}", "{L18}", "{V18}", "{F19}"],
     ["Change Request", "Kundenportal", "Reverse Proxy", "Rechenzentrum", "Elastic Load Balancer", "Rollback",
      "Service Desk", "Monitoring"])

case("ticket-de-control", "ticket", "de", "control: an automatic German incident with roles and no name",
     "stoerungsmeldung.txt", """
Störungsmeldung INC-2026-118204 (automatisch erzeugt)
Quelle: Überwachung Rechenzentrum, Regel "Speicherpfad ausgefallen"
Kategorie: Infrastruktur > Speichernetz
Dringlichkeit: Mittel    Auswirkung: Gering
Zugewiesen an: Team Speicher und Sicherung
Gemeldet von: Leitstand (Schichtleiter Nachtschicht)

Kurzbeschreibung
Ein Pfad zum Speichersystem ist auf zwei Hypervisor-Knoten ausgefallen. Die Redundanz ist eingeschränkt, der Betrieb läuft.

Verlauf
02:14  Alarm der Überwachung: Multipath meldet 3 von 4 Pfaden aktiv.
02:20  Leitstand prüft den Fibre-Channel-Switch im Brandabschnitt Nord. Port 17 zeigt CRC-Fehler.
02:45  Rufbereitschaft Netzwerk informiert. Der Bereitschaftsdienst tauscht das Glasfaserkabel und den Transceiver.
03:30  Pfad wieder aktiv. Der Teamleiter Betrieb bittet um Beobachtung bis zum Morgen.
07:05  Frühschicht bestätigt: keine weiteren Fehler. Die Datensicherung mit Veeam lief ohne Abbruch.

Nächste Schritte
- Der Hersteller erhält die Seriennummer des Transceivers zur Analyse.
- Der Änderungsmanager plant die Aktualisierung der Firmware auf dem Brocade-Switch im nächsten Wartungsfenster.
- Abschlussbericht an den Leiter Rechenzentrum und an den Informationssicherheitsbeauftragten.
""", [],
     ["Leitstand", "Schichtleiter", "Speichersystem", "Brandabschnitt", "Rufbereitschaft", "Bereitschaftsdienst",
      "Änderungsmanager", "Informationssicherheitsbeauftragten"])

# ---------------------------------------------------------------------------------------------------------------
# chat exports
# ---------------------------------------------------------------------------------------------------------------

case("chat-de-teams", "chat", "de", "German channel export, full names as senders and first names in the talk",
     "kanal-technik.txt", """
Chat-Export Microsoft Teams: Kanal "Cloud-Migration / Technik"
Exportiert am 09.12.2026

[09.12.2026 08:03] {P2}: Moin zusammen. Der Export der Exchange-Postfächer ist über Nacht durchgelaufen, 412 von 420.
[09.12.2026 08:05] {P6}: Moin {F2}. Welche acht fehlen?
[09.12.2026 08:06] {P2}: Die Funktionspostfächer der Radiologie. Größer als 50 GB, da greift das Limit.
[09.12.2026 08:11] {P7}: Kann ich übernehmen. {F6}, hast du noch den Zugang zum alten Archivsystem?
[09.12.2026 08:12] {P6}: Ja, aber nur über den Sprungserver in {T1}. Passwort liegt im Tresor.
[09.12.2026 08:20] {P7}: Passt. @{P2} kannst du Frau {L3} Bescheid geben? Sie wollte vor dem Umzug der Radiologie gefragt werden.
[09.12.2026 08:24] {P2}: Mache ich. {L3} ist heute allerdings auf dem Campus {T0}, ich schreibe ihr eine Mail.
[09.12.2026 08:41] {P6}: Kurze Frage in die Runde: bleibt der Hybrid-Connector oder bauen wir den zurück?
[09.12.2026 08:43] {P7}: Bleibt bis Ende Januar. Sagt auch {B5}, sonst bricht der Kalenderabgleich.
[09.12.2026 08:44] {P2}: (Daumen hoch)
[09.12.2026 09:02] {P6}: Danke {F7}, dann trage ich das im Betriebshandbuch so ein.
""", ["{P2}", "{P6}", "{P7}", "{L3}", "{T1}", "{T0}", "{B5}", "{F2}", "{F6}", "{F7}"],
     ["Funktionspostfächer", "Radiologie", "Archivsystem", "Sprungserver", "Tresor", "Hybrid-Connector",
      "Kalenderabgleich", "Betriebshandbuch"])

case("chat-en-slack", "chat", "en", "English channel export, logins as senders, lower case talk, a possessive",
     "proj-cloud-landing.txt", """
#proj-cloud-landing export, 2026-12-01

{V8}  9:02 AM
morning all. terraform plan for the hub VPC is green, 43 to add. ok to apply?

{V10}  9:04 AM
hold on @{V8}, security groups still reference the old CIDR. {F9} changed the address plan on Friday

{V9}  9:05 AM
yep, 10.80.0.0/14 now. sorry, should have pinged the channel. Updated sheet is in the wiki under Network / Address Plan

{V8}  9:11 AM
fixed and pushed. @{V10} can you review MR !212? {L12} from the vendor side wants the peering up before her workshop at 2

{V10}  9:30 AM
LGTM. One nit: the tag owner still says {F8}'s old team. Not blocking.

{V12}  9:42 AM
Hi, {F12} here from {B5}. Thanks both! Once peering is up I will start the Rancher install. Do I get a bastion login or do I go through {F10}?

{V10}  9:44 AM
through me for today. your account {V12} is requested, {P21} on the service desk has the ticket

{V8}  10:15 AM
applied. NAT gateway and both subnets are there. Grafana dashboard shows the tunnel up.
""", ["{V8}", "{V10}", "{V9}", "{V12}", "{L12}", "{B5}", "{P21}", "{F9}", "{F8}", "{F12}", "{F10}"],
     ["terraform", "security groups", "Address Plan", "Network", "Rancher", "bastion", "service desk", "Grafana"])

case("chat-ru-messenger", "chat", "ru", "Russian group chat of a messenger, full names as senders",
     "chat-pereezd.txt", """
[12.12.2026, 18:42] {RF2} {RL2}: Коллеги, переезд серверной в субботу в силе?
[12.12.2026, 18:43] {RF0} {RL0}: Да. Машина будет в 8 утра, пропуска на всех заказаны
[12.12.2026, 18:45] {RF3} {RL3}: Я с семи на площадке в {RT1}. Стойки там уже собраны, питание проверили вчера
[12.12.2026, 18:46] {RF2} {RL2}: {RF3}, спасибо! Кто выключает кластер?
[12.12.2026, 18:47] {RF0} {RL0}: Я. Сначала виртуальные машины, потом хранилище, потом коммутаторы. Резервная копия на ленте со среды
[12.12.2026, 18:50] {RF3} {RL3}: {RF0}, не забудь снять конфигурацию с межсетевого экрана. В прошлый раз у {RL4S}ого она потерялась
[12.12.2026, 18:51] {RF0} {RL0}: Уже сохранил, лежит на общем диске
[12.12.2026, 18:55] {RF2} {RL2}: Отлично. Провайдер подтвердил переключение канала на 14:00. Если что, звоните их дежурному, {RL1} на связи весь день
[12.12.2026, 18:56] {RF1} {RL1}: Подтверждаю, я на телефоне. Оптика в {RT1} проверена, запас по затуханию есть
[12.12.2026, 19:03] {RF3} {RL3}: Тогда до субботы. Термос и стяжки беру я :)
[12.12.2026, 19:10] {RF2} {RL2}: После запуска пишем сюда: почта, 1С, телефония, видеонаблюдение. По списку
""", ["{RF2} {RL2}", "{RF0} {RL0}", "{RF3} {RL3}", "{RF1} {RL1}", "{RL4S}ого", "{RT1}", "{RL1}", "{RF3}", "{RF0}"],
     ["серверной", "площадке", "кластер", "хранилище", "коммутаторы", "Резервная копия", "Провайдер",
      "видеонаблюдение"])

case("chat-ru-json-export", "chat", "ru", "Russian chat as a JSON export, a first name as sender, logins, a host",
     "result.json", """
{{
 "name": "Миграция в облако / рабочая",
 "type": "private_supergroup",
 "messages": [
  {{"id": 4411, "date": "2026-12-03T10:12:40", "from": "{RF4} {RL4}", "text": "Коллеги, тестовый стенд в облаке готов. Адрес бастиона пришлю в личку."}},
  {{"id": 4412, "date": "2026-12-03T10:14:02", "from": "{RF1}", "text": "{RF4}, а доступ для бухгалтерии когда? Мне нужно показать {RL2}у отчёты до пятницы."}},
  {{"id": 4413, "date": "2026-12-03T10:15:27", "from": "{RF4} {RL4}", "text": "Сегодня к вечеру. Учётки заведу по списку, логины как в домене: {RU1}, {RU2}."}},
  {{"id": 4414, "date": "2026-12-03T10:21:55", "from": "{RF0} {RL0}", "text": "Туннель IPsec до офиса в {RT0}е поднят, но DNS пока не резолвит внутренние имена. Смотрю."}},
  {{"id": 4415, "date": "2026-12-03T10:22:30", "from": "{RF1}", "text": "{RF0}, это надолго?"}},
  {{"id": 4416, "date": "2026-12-03T10:24:11", "from": "{RF0} {RL0}", "text": "Час. Надо добавить условную пересылку на контроллер домена dc01.{RBL0}.local."}},
  {{"id": 4417, "date": "2026-12-03T10:31:48", "from": "{RF4} {RL4}", "text": "Ок. И ещё: {RL3} просила не трогать сервер печати до конца смены."}},
  {{"id": 4418, "date": "2026-12-03T10:32:05", "from": "{RF1}", "text": "Принято. Спасибо!"}}
 ]
}}
""", ["{RF4} {RL4}", "{RF0} {RL0}", "{RL2}у", "{RU1}", "{RU2}", "{RT0}", "{RBL0}", "{RL3}", "{RF1}", "{RF0}"],
     ["Миграция", "стенд", "бастиона", "бухгалтерии", "отчёты", "Туннель", "контроллер домена", "сервер печати"])

case("chat-en-control", "chat", "en", "control: a channel of bots only, product and role names, no person",
     "ops-alerts.log", """
#ops-alerts export 2026-12-14 (bots only)

[06:00:02] Alertmanager: [FIRING:1] NodeDiskPressure (cluster=prod-eu-de, node=worker-07, severity=warning)
[06:00:03] Grafana: Dashboard "Kubernetes / Compute Resources" annotated: disk usage above 85 %
[06:04:51] Jenkins: Build #1182 of pipeline Nightly Regression finished: UNSTABLE, 3 tests failed in module Billing Export
[06:05:10] GitLab: Merge request !640 "Bump Terraform provider to 1.36" was merged into main by the Release Manager
[06:15:00] Backup Bot: Veeam job Daily Oracle Archive completed with Warning. Duration 01:12:44, 418 GB transferred
[06:30:00] Alertmanager: [RESOLVED] NodeDiskPressure (cluster=prod-eu-de, node=worker-07)
[07:00:00] Rota Bot: On-call handover. Primary: Platform Team, secondary: Database Team. The Duty Manager has been notified.
[07:12:36] Sentinel: Analytics rule "Impossible Travel" triggered for a Service Account, incident 20931 assigned to the Security Operations Center
[07:30:15] Ansible Tower: Job Template Patch Tuesday Linux started on inventory Staging by schedule
[07:58:40] Statuspage: Component Customer Portal changed from Degraded Performance to Operational
[08:00:00] Reminder: Change Advisory Board at 10:00, agenda in Confluence under Operations / Change Calendar
""", [],
     ["Alertmanager", "Grafana", "Jenkins", "Nightly Regression", "Release Manager", "Duty Manager",
      "Impossible Travel", "Patch Tuesday"])

# ---------------------------------------------------------------------------------------------------------------
# meeting minutes
# ---------------------------------------------------------------------------------------------------------------

case("minutes-de-kickoff", "minutes", "de", "German minutes in markdown, attendees with company in brackets, a task table",
     "protokoll-kickoff.md", """
# Protokoll Kick-off Cloud-Migration

Datum: 18.11.2026, 10:00 bis 12:15 Uhr
Ort: {T0}, Besprechungsraum Technikum
Protokoll: {P1}

## Teilnehmer
- {P0} ({C0}), Leiter IT-Infrastruktur
- {P1} ({B0}), Projektassistenz
- {P4} ({B0}), Betrieb
- {P5} ({C5}), Projektleiter
- {P12} ({B5}), Architektin
- entschuldigt: Dr. {P3} (Geschäftsführung)

## TOP 1 Ausgangslage
Herr {L0} stellt die Landschaft vor: 184 virtuelle Maschinen auf VMware, zwei Standorte ({T0} und {T1}), Speicher von NetApp. Der Vertrag für das Rechenzentrum in {T1} endet am 30.06.2027.

## TOP 2 Vorgehen
Herr {L5} schlägt drei Wellen vor. Welle 1 sind Test und Entwicklung, Welle 2 die Fachanwendungen, Welle 3 SAP. Frau {L12} ergänzt, dass die Netzwerkanbindung vor Welle 1 stehen muss.

## TOP 3 Risiken
- Lizenzen für Oracle sind ungeklärt (Hr. {L4} prüft).
- Der Betriebsrat muss bei der Einführung der neuen Überwachung beteiligt werden.

## Aufgaben
| Nr | Aufgabe | Wer | Bis |
|---|---|---|---|
| 1 | Liste der Schnittstellen liefern | {L4} | 27.11. |
| 2 | Angebot für die Standleitung einholen | {L0} | 04.12. |
| 3 | Entwurf Zielarchitektur | {L12} / {L5} | 11.12. |
| 4 | Termin mit dem Betriebsrat | {P1} | 20.11. |
""", ["{P0}", "{P1}", "{P4}", "{P5}", "{P12}", "{P3}", "{C0}", "{B0}", "{C5}", "{B5}", "{L0}", "{L5}", "{L12}",
      "{L4}", "{T0}", "{T1}"],
     ["Protokoll", "Teilnehmer", "Besprechungsraum", "Projektleiter", "Architektin", "Ausgangslage", "Betriebsrat",
      "Standleitung"])

case("minutes-en-steering", "minutes", "en", "English steering minutes, roles after names, decisions and actions with owners",
     "steering-minutes-06.txt", """
STEERING COMMITTEE - CLOUD PROGRAMME
Minutes of meeting no. 6, 8 December 2026, 14:00-15:10, video call

Present
  {P9}, Chief Information Officer, {C1} (chair)
  {P8}, Head of Platform Engineering, {B1}
  {P10}, Information Security Officer, {B1}
  {P16}, Engagement Lead, {C5}
  {P21}, Service Delivery Manager, {B5}
Apologies
  {P25} (Finance)

1. Status
{L16} reported that wave 1 is complete: 62 servers moved, two rollbacks. Budget consumed 41 %. {L9} asked why the {T3} warehouse systems slipped to January; {L8} explained the dependency on the new MPLS circuit from {B8}.

2. Security findings
{L10} presented the penetration test summary. One high finding (bastion host reachable from the guest Wi-Fi at {T3}) is closed. The Committee accepted the residual risk for the legacy FTP gateway until March.

3. Decisions
D-14  Wave 2 starts on 11 January. Owner: {L16}.
D-15  {B5} provides a second Kubernetes engineer at the agreed rate. Owner: {L21}.
D-16  Disaster recovery test moved to February. Owner: {L8}.

4. Actions
A-31  Send circuit delivery date from {B8} to the programme office - {P8} - 15 Dec
A-32  Update risk register and RACI - {P21} - 18 Dec
A-33  Confirm budget release with Finance - {P9} - 20 Dec

Next meeting: 12 January 2027. Minutes taken by {F21} {L21}.
""", ["{P9}", "{P8}", "{P10}", "{P16}", "{P21}", "{P25}", "{C1}", "{B1}", "{C5}", "{B5}", "{L16}", "{L9}", "{L8}",
      "{L10}", "{L21}", "{T3}", "{B8}"],
     ["Chief Information Officer", "Platform Engineering", "Engagement Lead", "Service Delivery Manager",
      "Apologies", "Finance", "Committee", "Kubernetes"])

case("minutes-ru-protocol", "minutes", "ru", "Russian protocol, surnames with initials, accusative and dative forms",
     "protokol-07.txt", """
ПРОТОКОЛ № 7
рабочего совещания по проекту «Перенос информационных систем в облако»

г. {RT0}                                                    26 ноября 2026 г.

Присутствовали:
от Заказчика ({RC0}): {RL4} {RF4[0]}. {RN4[0]}., генеральный директор; {RL0} {RF0[0]}. {RN0[0]}., начальник отдела ИТ; {RL1} {RF1[0]}. {RN1[0]}., финансовый директор;
от Исполнителя ({RC1}): {RL2} {RF2[0]}. {RN2[0]}., руководитель проекта; {RL3} {RF3[0]}. {RN3[0]}., ведущий инженер.

Повестка дня:
1. Итоги обследования инфраструктуры.
2. График переноса.
3. Разное.

Слушали:
1. {RL3S}у {RF3[0]}. {RN3[0]}. с отчётом об обследовании. Выявлено 96 виртуальных машин, из них 14 с устаревшей операционной системой Windows Server 2008.
2. {RL2}а {RF2[0]}. {RN2[0]}. о графике. Первая очередь: почта и файловые ресурсы, вторая очередь: 1С и база данных Oracle.

Решили:
1. Отчёт принять. Ответственный за список исключений: {RL0} {RF0[0]}. {RN0[0]}., срок до 04.12.2026.
2. График утвердить. {RL1} {RF1[0]}. {RN1[0]}. согласует бюджет второй очереди до 10.12.2026.
3. Поручить {RL0}у {RF0[0]}. {RN0[0]}. подготовить канал связи между офисом и складом в {RT1}.

Протокол вела: {RL3} {RF3[0]}. {RN3[0]}.
Утверждаю: _____________ {RF4[0]}. {RN4[0]}. {RL4}
""", ["{RL4}", "{RL0}", "{RL1}", "{RL2}", "{RL3}", "{RL3S}у", "{RL2}а", "{RL0}у", "{RB0}", "{RB1}", "{RT0}", "{RT1}"],
     ["ПРОТОКОЛ", "Присутствовали", "Заказчика", "Исполнителя", "Повестка дня", "Слушали", "Решили",
      "Ответственный"])

case("minutes-en-workshop", "minutes", "en", "English workshop notes in markdown, first names in the talk, an action table",
     "workshop-day2-notes.md", """
## Network design workshop, day 2 - notes

**Attendees:** {P11} ({B3}), {P13} ({B3}), {P14} ({B3} Network Team), {P17} ({C7}), {P18} ({B7})
**Scribe:** {F17}

### Discussion
- {F14} walked through the current WAN: hub in {T4}, 38 branch offices on DSL with an IPsec overlay. Branch routers are end of support.
- {P17}: {B7} proposes SD-WAN with two cloud on-ramps. {L11} is worried about the cost per branch.
- Agreed that the claims system (mainframe, IBM z/OS) stays on premises for now. Latency budget to the cloud is 12 ms.
- {L13} raised data residency: backups must not leave the country. Object Storage replication stays inside one region.
- Parking lot: who operates the Palo Alto firewalls after go-live? {F18} to bring a proposal.

### Action items
| # | Action | Owner | Due |
|---|--------|-------|-----|
| 1 | Share branch inventory incl. circuit IDs | {F14} {L14[0]}. | 12 Dec |
| 2 | Cost model per branch, three variants | {L17} | 16 Dec |
| 3 | Check residency clause with Legal | {P13} | 16 Dec |
| 4 | Operating model for firewalls | {L18} | 19 Dec |
| 5 | Book room in {T4} for day 3 | {F11} | asap |

### Open questions
- Is the regulator notification needed before the pilot? ({L13} asks Compliance.)
""", ["{P11}", "{P13}", "{P14}", "{P17}", "{P18}", "{B3}", "{C7}", "{B7}", "{L11}", "{L13}", "{L17}", "{L18}",
      "{T4}", "{F17}", "{F14}", "{F11}"],
     ["Attendees", "Scribe", "Network Team", "Parking lot", "Object Storage", "Palo Alto", "Compliance",
      "mainframe"])

case("minutes-mixed-jourfixe", "minutes", "mixed", "German and English notes of a weekly call, to-dos with owners",
     "jourfixe-kw50.txt", """
Jour fixe Cloud Platform, KW 50, 10.12.2026 (Notizen, nicht abgestimmt)

Teilnehmer: {P5} ({B5}), {P0}, {P4}, {P22} (alle {B0}), {P15} (remote, {C7})

1) Status Landing Zone
- {L5}: Hub-VPC und Transit sind deployed, Terraform state liegt im Object Storage. Pipeline läuft grün.
- {F15}: the identity federation with Entra ID works for admins, not yet for the break-glass accounts. She needs a test user from {B0}.
- {L22} fragt nach dem Logging. Antwort: Audit-Logs gehen 180 Tage in den Bucket, danach Archiv.

2) Offene Punkte aus der letzten Woche
- Firewall-Cluster: Lieferung verzögert sich, neuer Termin KW 2. {L4} klärt mit dem Lieferanten, ob ein Leihgerät möglich ist.
- Naming convention: decision needed. Vorschlag {L15}: <env>-<region>-<service>-<nn>. Herr {L0} will den Ortsnamen im Hostnamen behalten (srv-{TL0}-01 statt srv-de1-01).
- Kostenstellen als Tags: {F4} liefert die Liste aus SAP.

3) To-dos
[ ] {L4}: Leihgerät anfragen, bis Freitag
[ ] {L22}: Testuser für Federation anlegen, heute
[ ] {P15}: runbook for break-glass, review by {F5}
[ ] {L0}: Entscheidung Naming bis zum nächsten Jour fixe

Nächster Termin: 17.12., 9 Uhr, Teams.
""", ["{P5}", "{P0}", "{P4}", "{P22}", "{P15}", "{B5}", "{B0}", "{C7}", "{L5}", "{L22}", "{L4}", "{L15}", "{L0}",
      "{TL0}", "{F15}", "{F4}"],
     ["Jour fixe", "Teilnehmer", "Landing Zone", "Terraform", "Object Storage", "Firewall-Cluster", "Leihgerät",
      "Kostenstellen"])

# ---------------------------------------------------------------------------------------------------------------
# configuration and log files
# ---------------------------------------------------------------------------------------------------------------

case("log-en-sshd-sudo", "config", "en", "auth log: logins of people, host names with a brand and a site",
     "auth.log", """
Dec  9 02:11:07 {BL1}-{TL3}-bastion01 sshd[21877]: Accepted publickey for {V8} from 10.80.4.17 port 51122 ssh2: ED25519 SHA256:examplefingerprint
Dec  9 02:11:07 {BL1}-{TL3}-bastion01 sshd[21877]: pam_unix(sshd:session): session opened for user {V8}(uid=1104) by (uid=0)
Dec  9 02:12:40 {BL1}-{TL3}-bastion01 sudo:  {V8} : TTY=pts/0 ; PWD=/home/{V8} ; USER=root ; COMMAND=/usr/bin/systemctl restart haproxy
Dec  9 02:14:02 {BL1}-{TL3}-bastion01 sshd[21990]: Failed password for invalid user {V10} from 10.80.4.23 port 40218 ssh2
Dec  9 02:14:05 {BL1}-{TL3}-bastion01 sshd[21990]: Failed password for invalid user {V10} from 10.80.4.23 port 40218 ssh2
Dec  9 02:14:09 {BL1}-{TL3}-bastion01 sshd[21990]: Connection closed by invalid user {V10} 10.80.4.23 port 40218 [preauth]
Dec  9 02:20:31 {BL1}-{TL3}-db02 sshd[1432]: Accepted password for {U9} from 10.80.4.17 port 51190 ssh2
Dec  9 02:21:15 {BL1}-{TL3}-db02 sudo:  {U9} : command not allowed ; TTY=pts/1 ; PWD=/var/lib/pgsql ; USER=postgres ; COMMAND=/usr/bin/pg_dumpall
Dec  9 02:21:15 {BL1}-{TL3}-db02 sudo: pam_unix(sudo:auth): authentication failure; logname={U9} uid=1211 euid=0 tty=/dev/pts/1 ruser={U9} rhost=  user={U9}
Dec  9 02:30:00 {BL1}-{TL3}-bastion01 CRON[22310]: (root) CMD (/usr/local/sbin/rotate-keys.sh --notify {V21}@{D1})
Dec  9 02:30:02 {BL1}-{TL3}-bastion01 postfix/smtp[22344]: 4F1A2C0E11: to=<{V21}@{D1}>, relay=mail.{D1}[10.80.1.25]:25, status=sent (250 2.0.0 Ok)
Dec  9 02:41:55 {BL1}-{TL3}-bastion01 sshd[22871]: Disconnected from user {V8} 10.80.4.17 port 51122
Dec  9 02:41:55 {BL1}-{TL3}-bastion01 systemd-logind[811]: Session 412 logged out. Waiting for processes to exit.
""", ["{BL1}", "{TL3}", "{V8}", "{V10}", "{U9}", "{V21}"],
     ["Accepted publickey", "session opened", "systemctl", "haproxy", "Failed password", "authentication failure",
      "postfix", "systemd-logind"])

case("log-en-windows-events", "config", "en", "Windows security events: DOMAIN\\login, workstation names, LDAP DNs",
     "security-events.log", r"""
TimeCreated  : 08.12.2026 07:14:22
ProviderName : Microsoft-Windows-Security-Auditing
Id           : 4740
Message      : A user account was locked out.
    Subject:
        Security ID:      SYSTEM
        Account Name:     {BU4}-DC01$
        Account Domain:   {BU4}
    Account That Was Locked Out:
        Security ID:      {BU4}\{V20}
        Account Name:     {V20}
    Additional Information:
        Caller Computer Name:  WS-{TU3}-0417

TimeCreated  : 08.12.2026 07:15:03
Id           : 4625
Message      : An account failed to log on.
        Account Name:     {U25}
        Account Domain:   {BU4}
        Failure Reason:   Unknown user name or bad password.
        Workstation Name: WS-{TU3}-0417
        Source Network Address: 10.21.7.88

TimeCreated  : 08.12.2026 07:31:40
Id           : 5136
Message      : A directory service object was modified.
        Subject Account Name:  adm-{V21}
        Object DN:  CN={L20}\, {F20},OU=Users,OU={T3},OU=Sites,DC=corp,DC={BL4},DC=example
        Attribute:  manager
        Value:      CN={L25}\, {F25},OU=Users,OU=Headquarters,DC=corp,DC={BL4},DC=example

TimeCreated  : 08.12.2026 07:32:11
Id           : 4728
Message      : A member was added to a security-enabled global group.
        Member:  CN={P21},OU=Admins,DC=corp,DC={BL4},DC=example
        Group:   {BU4}\GG-Cloud-Operators
""", ["{BU4}", "{V20}", "{TU3}", "{U25}", "{V21}", "{L20}", "{L25}", "{T3}", "{BL4}", "{P21}"],
     ["Security-Auditing", "Account Name", "Account Domain", "Caller Computer Name", "Failure Reason",
      "Workstation Name", "directory service object", "Headquarters"])

case("conf-de-ini", "config", "de", "German INI file: comment header with changed-by lines, owner and contact fields",
     "sicherungsauftrag.ini", r"""
; ---------------------------------------------------------------
; Sicherungsauftrag Dateiserver, Konfiguration des Agenten
; erstellt:      12.03.2024  {P4}
; geändert von:  {F22[0]}. {L22}, 02.09.2026 (neues Ziel Objektspeicher)
; geändert von:  {A5} ({B5}), 30.11.2026 (Aufbewahrung 35 Tage)
; Freigabe:      Hr. {L0}
; ---------------------------------------------------------------

[Allgemein]
Auftragsname = Dateiserver-Taeglich
Mandant = {BL0}
Standort = {T1}
Verantwortlich = {P22}
Kontakt = {U22}@{D0}
Vertretung = {U4}@{D0}

[Quelle]
Server = fs01.{TL1}.{BL0}.local
Freigaben = \\fs01\Konstruktion; \\fs01\Vertrieb; \\fs01\Personal
Ausschluss = *.tmp; ~$*; Papierkorb

[Ziel]
Typ = S3
Endpunkt = https://obs.eu-de.cloud.example
Bucket = {BL0}-sicherung-{TL1}
Verschluesselung = AES256
Aufbewahrung_Tage = 35

[Zeitplan]
Vollsicherung = Sonntag 01:00
Inkrementell = Montag-Samstag 22:30
Bandbreite_Mbit = 200

[Benachrichtigung]
Bei_Fehler = {U22}@{D0}; servicedesk@{D0}
Bei_Erfolg = keine
Betreff = [Sicherung] %STATUS% %AUFTRAG% auf %SERVER%
""", ["{P4}", "{L22}", "{A5}", "{B5}", "{L0}", "{BL0}", "{T1}", "{P22}", "{U22}", "{U4}", "{TL1}"],
     ["Sicherungsauftrag", "Dateiserver", "Objektspeicher", "Verantwortlich", "Vertretung", "Konstruktion",
      "Papierkorb", "Vollsicherung"])

case("yaml-en-k8s-annotations", "config", "en", "Kubernetes manifest: owner and contact annotations, namespace and registry with a brand",
     "order-gateway.yaml", """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-gateway
  namespace: {BL1}-shop-prod
  labels:
    app.kubernetes.io/name: order-gateway
    app.kubernetes.io/part-of: webshop
    cost-center: "CC-4410"
  annotations:
    owner: "{P10}"
    contact: "{U10}@{D1}"
    team: "Platform Engineering"
    on-call: "{V8}, {V9}"
    change-ticket: "CHG0031127 approved by {F9[0]}. {L9}"
    last-applied-by: "{V8}@{BL1}-{TL3}-jump01"
spec:
  replicas: 3
  selector:
    matchLabels:
      app.kubernetes.io/name: order-gateway
  template:
    metadata:
      labels:
        app.kubernetes.io/name: order-gateway
    spec:
      imagePullSecrets:
        - name: registry-{BL1}
      containers:
        - name: gateway
          image: registry.{D1}/shop/order-gateway:4.18.2
          ports:
            - containerPort: 8080
          env:
            - name: SPRING_PROFILES_ACTIVE
              value: production
            - name: KAFKA_BOOTSTRAP
              value: kafka-0.kafka.{BL1}-shop-prod.svc.cluster.local:9092
            - name: SUPPORT_MAILBOX
              value: {V21}@{D5}
          resources:
            requests: {{cpu: 250m, memory: 512Mi}}
            limits: {{cpu: "1", memory: 1Gi}}
          readinessProbe:
            httpGet: {{path: /actuator/health, port: 8080}}
""", ["{BL1}", "{P10}", "{U10}", "{V8}", "{V9}", "{L9}", "{TL3}", "{V21}", "{BL5}"],
     ["Deployment", "namespace", "annotations", "Platform Engineering", "webshop", "containerPort",
      "readinessProbe", "production"])

case("tf-en-tags", "config", "en", "Terraform code: author comment, owner and site tags, resource names with brand and site",
     "network-tf.txt", """
# network.tf - hub network for the {B6} landing zone
# author: {P23} <{U23}@{D6}>
# reviewed: {F5[0]}. {L5}, {C5}

locals {{
  common_tags = {{
    Owner       = "{U22}"
    Contact     = "{U22}@{D6}"
    CostCenter  = "4711-IT"
    Site        = "{T2}"
    ManagedBy   = "Terraform"
    Environment = "production"
  }}
}}

resource "opentelekomcloud_vpc_v1" "hub" {{
  name = "vpc-{BL6}-hub"
  cidr = "10.96.0.0/16"
  tags = local.common_tags
}}

resource "opentelekomcloud_vpc_subnet_v1" "transit" {{
  name       = "snet-{BL6}-{TL2}-transit"
  vpc_id     = opentelekomcloud_vpc_v1.hub.id
  cidr       = "10.96.0.0/24"
  gateway_ip = "10.96.0.1"
  dns_list   = ["100.125.4.25", "100.125.129.199"]
}}

resource "opentelekomcloud_networking_secgroup_v2" "admin" {{
  name        = "sg-admin-{TL2}"
  description = "SSH and RDP from the admin network, requested by {P22} (ticket 88213)"
}}

# TODO({A23}): replace the static route below when the Direct Connect of {B8} is delivered
resource "opentelekomcloud_vpc_route_v2" "to_warehouse" {{
  type        = "peering"
  nexthop     = var.peering_id
  destination = "172.22.40.0/21" # warehouse {T5}
  vpc_id      = opentelekomcloud_vpc_v1.hub.id
}}

output "hub_vpc_id" {{
  value = opentelekomcloud_vpc_v1.hub.id
}}
""", ["{B6}", "{P23}", "{U23}", "{BL6}", "{L5}", "{C5}", "{U22}", "{T2}", "{TL2}", "{P22}", "{A23}", "{B8}", "{T5}"],
     ["Owner", "Contact", "CostCenter", "ManagedBy", "Terraform", "Environment", "Direct Connect", "warehouse"])

case("gitlog-de-authors", "config", "de", "git log lines: authors with mail, German subjects that name people, trailers",
     "git-log.log", """
$ git log --date=short --pretty=format:'%h %ad %an <%ae> %s' -n 9
a91f3c2 2026-12-08 {P2} <{U2}@{D2}> Netzplan: VLAN 214 für die Radiologie ergänzt
7be04d1 2026-12-08 {P2} <{U2}@{D2}> Merge branch 'feature/pacs-umzug' into main
3d2e8aa 2026-12-07 {P7} <{V7}@{D2}> PACS-Umzug: Speicherklasse auf Hochleistung gesetzt, Wunsch von Dr. {L19}
c0ffee1 2026-12-07 {V24} <{V24}@{D2}> Tippfehler im Betriebshandbuch
91ab7f0 2026-12-04 {P7} <{V7}@{D2}> Revert "Sicherung: Aufbewahrung 14 Tage" (Rücksprache mit {L6})
5e11d07 2026-12-03 {P6} <{U6}@{D2}> Sicherung: Aufbewahrung 14 Tage
2f9c6b3 2026-12-02 {P17} <{U17}@{D7}> Ansible: Rolle für den Zeitserver, getestet in {T1}
8a44e10 2026-12-01 {P6} <{U6}@{D2}> Firewall: Regel für Labor {B2} Süd -> HL7-Schnittstelle
e7d5512 2026-11-30 {P2} <{U2}@{D2}> Erste Fassung Terraform für das Klinikinformationssystem

$ git log -1 --format=%B a91f3c2
Netzplan: VLAN 214 für die Radiologie ergänzt

Co-authored-by: {P17} <{U17}@{D7}>
Signed-off-by: {P2} <{U2}@{D2}>
Reviewed-by: {L24}, {F24}
""", ["{P2}", "{U2}", "{BL2}", "{P7}", "{V7}", "{L19}", "{V24}", "{L6}", "{P6}", "{U6}", "{P17}", "{U17}", "{BL7}",
      "{T1}", "{B2}", "{L24}, {F24}"],
     ["Netzplan", "Radiologie", "Speicherklasse", "Hochleistung", "Betriebshandbuch", "Aufbewahrung", "Zeitserver",
      "Klinikinformationssystem"])

case("conf-ru-nginx", "config", "ru", "nginx configuration with Russian comments: author, changed by, hosts and certificate paths",
     "portal.conf", """
# Обратный прокси для портала заказов
# Автор: {RL0} {RF0[0]}.{RN0[0]}., отдел ИТ
# Изменил: {RU2}, 14.10.2026 - добавил сертификат
# Изменила: {RL3} {RF3}, 02.12.2026 - новый адрес сервера приложений в облаке
# Согласовано: {RL4} ({RC0})

upstream portal_backend {{
    server app01.{RBL0}.local:8080 max_fails=3 fail_timeout=30s;
    server 10.60.12.21:8080 backup;   # облачный узел, {RT0}
    keepalive 32;
}}

server {{
    listen 443 ssl http2;
    server_name zakaz.{D9} portal.{D9};

    ssl_certificate     /etc/nginx/ssl/{RBL0}_2026.crt;
    ssl_certificate_key /etc/nginx/ssl/{RBL0}_2026.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    access_log /var/log/nginx/portal_access.log main;
    error_log  /var/log/nginx/portal_error.log warn;

    # Ограничение доступа к разделу администратора: только сеть офиса
    location /admin/ {{
        allow 192.168.14.0/24;
        deny  all;
        proxy_pass http://portal_backend;
    }}

    location / {{
        proxy_pass http://portal_backend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 120s;
    }}
}}

# Контакт при сбоях: дежурный администратор, {RU0}@{D9}, тел. 2-14
""", ["{RL0}", "{RU2}", "{RL3} {RF3}", "{RL4}", "{RB0}", "{RBL0}", "{RT0}", "{RU0}"],
     ["Обратный прокси", "Автор", "Согласовано", "сертификат", "upstream", "proxy_pass", "Ограничение доступа",
      "дежурный администратор"])

# ---------------------------------------------------------------------------------------------------------------
# spreadsheets as text
# ---------------------------------------------------------------------------------------------------------------

case("sheet-de-inventory", "sheet", "de", "German server inventory as CSV: owner and deputy columns, host names with brand and site",
     "serverliste.csv", """
Servername;Funktion;Betriebssystem;vCPU;RAM_GB;Standort;Raum;Verantwortlicher;Vertreter;Fachbereich;Bemerkung
{BL0}-{TL0}-dc01;Domänencontroller;Windows Server 2019;4;16;{T0};RZ1 Reihe B;{L4}, {F4};{L22}, {F22};IT-Betrieb;
{BL0}-{TL0}-sql03;Datenbank MES;Windows Server 2016 / SQL Server 2017;16;128;{T0};RZ1 Reihe B;{L4}, {F4};{P0};Fertigung;Lizenz prüfen
{BL0}-{TL1}-fs01;Dateiserver;Windows Server 2019;8;32;{T1};Technikraum EG;{L22}, {F22};{L4}, {F4};Konstruktion;4,1 TB CAD-Daten
{BL0}-{TL0}-erp-app1;SAP ERP Applikation;SLES 15 SP4;16;256;{T0};RZ1 Reihe D;{P0};extern ({B5});Finanzen;Welle 3
{BL0}-{TL0}-erp-db1;SAP HANA;SLES 15 SP4;64;768;{T0};RZ1 Reihe D;{P0};extern ({B5});Finanzen;Welle 3, Bare Metal?
srv-zeiterfassung;Zeiterfassung;Windows Server 2012 R2;2;8;{T1};Technikraum EG;{L1}, {F1};;Personal;Altsystem, Hersteller {C6}
{BL0}-{TL0}-web02;Intranet;Ubuntu 22.04;4;8;{T0};RZ1 Reihe A;{V24};{V22};Kommunikation;Zugang über {V24}@{D0}
{BL0}-{TL0}-bkp01;Sicherungsserver Veeam;Windows Server 2022;8;64;{T0};RZ2;{L22}, {F22};{L4}, {F4};IT-Betrieb;Band-Bibliothek angeschlossen
""", ["{BL0}", "{TL0}", "{TL1}", "{T0}", "{T1}", "{L4}, {F4}", "{L22}, {F22}", "{L4}", "{L22}", "{P0}", "{B5}",
      "{L1}, {F1}", "{C6}", "{V24}", "{V22}"],
     ["Servername", "Betriebssystem", "Standort", "Verantwortlicher", "Vertreter", "Fachbereich",
      "Domänencontroller", "Technikraum"])

case("sheet-en-contacts", "sheet", "en", "English contact list as TSV: names in two orders, roles, companies, mail addresses",
     "project-contacts.tsv", """
Name\tRole\tCompany\tSite\tE-mail\tPhone\tEscalation level\tNotes
{L9}, {F9}\tChief Information Officer\t{C1}\t{T3}\t{U9}@{D1}\t+44 20 7946 0142\t3\tsponsor, budget owner
{P8}\tHead of Platform Engineering\t{B1}\t{T3}\t{V8}@{D1}\t+44 20 7946 0155\t2\tfirst contact for network
{P10}\tInformation Security Officer\t{B1}\tremote\t{U10}@{D1}\t+44 7700 900318\t2\tsigns firewall changes
{F25[0]}. {L25}\tWarehouse IT Lead\t{B1}\t{T5}\t{V25}@{D1}\t+420 555 014 207\t1\ton site Tue-Thu only
{P16}\tEngagement Lead\t{C5}\t{T2}\t{U16}@{D5}\t+49 9999 555-0171\t2\t
{P21}\tService Delivery Manager\t{B5}\t\t{V21}@{D5}\t+49 9999 555-0172\t1\t24x7 duty phone
Service Desk\tService Desk\t{B1}\t\tservicedesk@{D1}\t+44 20 7946 0100\t0\tno named person
{P20}\tAccount Manager\t{C8}\t\t{U20}@{D8}\t+49 9999 555-0190\t2\tMPLS and Direct Connect orders
""", ["{L9}, {F9}", "{C1}", "{T3}", "{U9}", "{BL1}", "{P8}", "{V8}", "{B1}", "{P10}", "{U10}", "{L25}", "{V25}",
      "{T5}", "{P16}", "{C5}", "{T2}", "{U16}", "{BL5}", "{P21}", "{V21}", "{B5}", "{P20}", "{C8}", "{U20}", "{BL8}"],
     ["Escalation level", "Chief Information Officer", "Platform Engineering", "Information Security Officer",
      "Warehouse", "Engagement Lead", "Service Delivery Manager", "Account Manager"])

case("sheet-ru-inventory", "sheet", "ru", "Russian server inventory as CSV: surnames with initials in the owner column",
     "perechen-serverov.csv", """
Имя сервера;Назначение;ОС;ЦП;ОЗУ, ГБ;Площадка;Ответственный;Подразделение;Примечание
srv-{RBL0}-dc1;Контроллер домена;Windows Server 2019;4;16;{RT0};{RL0} {RF0[0]}.{RN0[0]}.;Отдел ИТ;
srv-{RBL0}-1c;Сервер 1С:Предприятие;Windows Server 2016;16;128;{RT0};{RL0} {RF0[0]}.{RN0[0]}.;Бухгалтерия;владелец данных: {RL1} {RF1[0]}.{RN1[0]}.
srv-{RBL0}-sql;Microsoft SQL Server 2017;Windows Server 2016;16;256;{RT0};{RL2} {RF2[0]}.{RN2[0]}.;Отдел ИТ;лицензия на ядра
fs-{RTL1}-01;Файловый сервер;Windows Server 2012 R2;4;32;{RT1};{RL3} {RF3[0]}.{RN3[0]}.;Склад;устаревшая ОС
mail-{RBL0};Почтовый сервер Exchange 2016;Windows Server 2016;8;64;{RT0};{RL2} {RF2[0]}.{RN2[0]}.;Отдел ИТ;перенос в первую очередь
vks-01;Видеоконференцсвязь;Astra Linux 1.7;8;16;{RT0};{RL4} {RF4[0]}.{RN4[0]}.;Администрация;подрядчик {RC1}
wms-{RTL1}-app;Складская система;Red Hat Enterprise Linux 8;8;32;{RT1};{RL3} {RF3[0]}.{RN3[0]}.;Склад;договор поддержки до 2027
wms-{RTL1}-db;PostgreSQL 14;Red Hat Enterprise Linux 8;8;64;{RT1};{RU3};Склад;учётная запись администратора {RU3}
""", ["{RBL0}", "{RT0}", "{RL0}", "{RL1}", "{RL2}", "{RTL1}", "{RT1}", "{RL3}", "{RL4}", "{RB1}", "{RU3}"],
     ["Имя сервера", "Назначение", "Площадка", "Ответственный", "Подразделение", "Примечание", "Контроллер домена",
      "Бухгалтерия"])

case("sheet-de-licences", "sheet", "de", "German licence list as a markdown table: licensee and contact columns, notes",
     "lizenzuebersicht.md", """
# Lizenzübersicht Stand 01.12.2026

| Produkt | Hersteller | Metrik | Anzahl | Vertragsnummer | Lizenznehmer | Ansprechpartner | Ablauf |
|---|---|---|---|---|---|---|---|
| Windows Server 2022 Datacenter | Microsoft | Kerne | 256 | V-99-20417 | {C2} | {P6} | 30.06.2027 |
| SQL Server 2019 Enterprise | Microsoft | Kerne | 48 | V-99-20417 | {C2} | {P6} | 30.06.2027 |
| vSphere Enterprise Plus | VMware | Sockel | 24 | 99412-BR | {B2} Service GmbH | {L7}, {F7} | 14.02.2027 |
| Oracle Database EE | Oracle | Prozessor | 8 | CSI 9942117 | {C2} | Dr. {P19} | unbefristet |
| Veeam Backup & Replication | Veeam | Instanzen | 300 | 0099-4411 | {B2} Service GmbH | {L7}, {F7} | 31.03.2027 |
| Citrix Virtual Apps | Citrix | Benutzer | 850 | LA-9941-B | {C2} | {P2} | 31.12.2026 |
| Krankenhausinformationssystem | {C7} | Betten | 1 200 | KIS-2019-04 | {C2} | {P17} (Hersteller) | 31.12.2028 |

Anmerkungen
- Die Oracle-Lizenzen sind an die Hardware in {T1} gebunden. Frau Dr. {L19} klärt mit dem Hersteller, ob ein Umzug in die Cloud erlaubt ist.
- Für Citrix läuft die Verlängerung über den Einkauf, Bestellung durch Herrn {L2} bis 15.12.
- Wartung für das Krankenhausinformationssystem: Hotline von {B7}, erreichbar werktags.
""", ["{C2}", "{B2}", "{P6}", "{L7}, {F7}", "{L7}", "{P19}", "{L19}", "{P2}", "{L2}", "{C7}", "{P17}", "{B7}",
      "{T1}"],
     ["Lizenzübersicht", "Hersteller", "Vertragsnummer", "Lizenznehmer", "Ansprechpartner", "Datacenter", "Citrix",
      "Krankenhausinformationssystem"])

case("sheet-ru-control", "sheet", "ru", "control: a Russian licence list with departments and roles, no name",
     "reestr-licenziy.csv", """
Наименование;Производитель;Тип лицензии;Количество;Срок действия;Ответственное подразделение;Статус;Комментарий
Windows Server 2022 Standard;Microsoft;На ядро;128;Бессрочно;Отдел системного администрирования;Действует;Перенос в облако разрешён при наличии Software Assurance
Microsoft SQL Server 2019 Standard;Microsoft;На ядро;32;Бессрочно;Отдел баз данных;Действует;Проверить условия при переезде
1С:Предприятие 8.3 Корпорация;1С;Серверная и клиентские;1 + 250;Бессрочно;Бухгалтерия;Действует;Ключи защиты программные
Astra Linux Special Edition;Астра;На сервер;40;31.12.2027;Отдел информационной безопасности;Действует;Сертификат соответствия приложен
Postgres Pro Enterprise;Postgres Professional;На ядро;16;30.06.2027;Отдел баз данных;Истекает;Продление через Отдел закупок
Veeam Backup & Replication;Veeam;На экземпляр;200;01.03.2027;Отдел системного администрирования;Действует;Резервное копирование в Объектное хранилище
Zabbix;Zabbix;Свободная лицензия;-;-;Дежурная смена;Действует;Техническая поддержка не куплена
VMware vSphere Standard;VMware;На процессор;24;Истёк 01.09.2026;Отдел системного администрирования;Истёк;Замена на облачную Виртуализацию по Плану миграции
Антивирусная защита рабочих станций;-;На устройство;600;15.05.2027;Отдел информационной безопасности;Действует;Главный инженер просил отчёт о покрытии
Электронная подпись, Удостоверяющий центр;-;На пользователя;35;Ежегодно;Канцелярия;Действует;Ответственный: Начальник канцелярии
""", [],
     ["Наименование", "Производитель", "Бессрочно", "Корпорация", "Отдел закупок", "Дежурная смена",
      "Главный инженер", "Удостоверяющий центр"])

# ---------------------------------------------------------------------------------------------------------------
# firewall rule tables
# ---------------------------------------------------------------------------------------------------------------

case("fw-en-rules-csv", "firewall", "en", "rule export as CSV: rule and object names with brand and site in capitals, requested-by comments",
     "fw-policy-export.csv", """
rule_id,name,source,destination,service,action,log,comment
101,ALLOW-{BU4}-{TU3}-TO-CLOUD-SAP,NET-{TU3}-WAREHOUSE-10.21.0.0_16,GRP-CLOUD-SAP-APP,tcp/3200-3299;tcp/3600,accept,yes,requested by {P25} CHG0030412
102,ALLOW-{BU4}-HQ-ADMIN-SSH,HOST-{V21}-LAPTOP-10.20.8.44,GRP-CLOUD-BASTION,tcp/22,accept,yes,temporary until 31 Jan - {F21}
103,ALLOW-DC-REPLICATION,HOST-{BU4}-DC01;HOST-{BU4}-DC02,HOST-CLOUD-DC03,tcp/88;tcp/389;tcp/445;tcp/49152-65535,accept,no,AD replication approved by {F10[0]}. {L10}
104,ALLOW-{BU5}-SUPPORT-VPN,NET-{BU5}-SUPPORT-198.51.100.0_28,GRP-CLOUD-MGMT,tcp/443;tcp/22,accept,yes,vendor access {C5} / contact {U16}@{D5}
105,DENY-GUEST-WIFI-{TU3},NET-{TU3}-GUEST-172.31.0.0_20,ANY-INTERNAL,any,drop,yes,pen test finding 7 ({L10})
106,ALLOW-PRINT-{TU5}-DEPOT,NET-{TU5}-DEPOT-10.23.4.0_24,HOST-PRINTSRV-10.20.2.15,tcp/9100;tcp/631,accept,no,label printers depot {T5}
107,ALLOW-MONITORING,HOST-ZABBIX-PROXY-10.20.2.30,ANY-INTERNAL,tcp/10050;icmp,accept,no,
108,ALLOW-{BU8}-MPLS-BGP,HOST-{BU8}-PE-192.0.2.1,HOST-FW-{BU4}-{TU3}-01,tcp/179,accept,yes,carrier peering - {P20}
999,CLEANUP,any,any,any,drop,yes,default deny
""", ["{BU4}", "{TU3}", "{P25}", "{V21}", "{F21}", "{L10}", "{BU5}", "{C5}", "{U16}", "{BL5}", "{TU5}", "{T5}",
      "{BU8}", "{P20}"],
     ["destination", "requested by", "ALLOW-DC-REPLICATION", "ALLOW-MONITORING", "ZABBIX", "CLEANUP",
      "default deny", "accept"])

case("fw-de-table", "firewall", "de", "German rule table in markdown: rule and object names with brand and town, a requester column",
     "regelwerk-auszug.md", """
# Firewall-Regelwerk Standort {T0} (Auszug für die Migration)

| Nr. | Regelname | Quelle | Ziel | Dienst | Aktion | Angefordert von | Bemerkung |
|---|---|---|---|---|---|---|---|
| 12 | {BU0}_{TU0}_Fertigung_nach_SAP | Netz_Fertigung_Halle2 | SAP_Applikationsserver | TCP 3200-3299 | Erlauben | {P4} | seit 2019, bleibt |
| 13 | {BU0}_{TU1}_Konstruktion_Dateiserver | Netz_{T1}_Konstruktion | fs01 | SMB 445 | Erlauben | {L22}, {F22} | zieht in Welle 2 um |
| 17 | Fernwartung_{B6} | {B6}_Fernwartung_203.0.113.16/29 | Zeiterfassung | TCP 443, 8443 | Erlauben | Hr. {L0} | Wartungsvertrag, jährlich prüfen |
| 21 | Gäste_WLAN_Internet | Netz_Gäste | Internet | HTTP, HTTPS, DNS | Erlauben | Geschäftsführung | Drosselung 20 Mbit |
| 24 | {B5}_Migration_temporär | {B5}_Migrationsnetz_10.44.8.0/24 | Alle_Server | TCP 22, 443, 8443 | Erlauben | {P5} ({B5}) | befristet bis 31.03.2027 |
| 30 | Sperre_Altnetz | Netz_Altbau | Alle_Server | Alle | Verwerfen | {F1[0]}. {L1} | nach Audit 2025 |

Hinweise
- Die Objekte mit dem Präfix {BU0}_ stammen aus dem alten Regelwerk und werden beim Umzug auf die Cloud-Firewall umbenannt.
- Regel 17: Der Dienstleister {C6} greift über einen Sprungserver zu, Ansprechpartner dort ist Frau {L24}.
- Offene Frage von Herrn {L4}: Soll das Protokollieren für Regel 21 eingeschaltet bleiben? Der Datenschutzbeauftragte prüft das.
""", ["{T0}", "{BU0}", "{TU0}", "{P4}", "{TU1}", "{T1}", "{L22}, {F22}", "{B6}", "{L0}", "{B5}", "{P5}", "{L1}",
      "{C6}", "{L24}", "{L4}"],
     ["Regelwerk", "Regelname", "Angefordert von", "Zeiterfassung", "Geschäftsführung", "Sprungserver",
      "Datenschutzbeauftragte", "Verwerfen"])

case("fw-en-appliance-config", "firewall", "en", "firewall appliance configuration: address objects, policy names and comments with names",
     "fw-running.conf", """
config firewall address
    edit "{BU3}-{TU4}-LAN"
        set subnet 10.30.0.0 255.255.0.0
        set comment "head office {T4}, owner {P14}"
    next
    edit "{BU3}-BRANCH-{TU5}"
        set subnet 10.38.12.0 255.255.255.0
        set comment "branch office, contact {U13}@{D3}"
    next
    edit "{BU7}-REMOTE-SUPPORT"
        set subnet 198.51.100.64 255.255.255.240
        set comment "vendor {C7}, requested by {F11[0]}. {L11} 2026-11-19"
    next
end
config firewall policy
    edit 41
        set name "{BL3}-claims-to-cloud"
        set srcintf "port3"
        set dstintf "ipsec-cloud-1"
        set srcaddr "{BU3}-{TU4}-LAN"
        set dstaddr "CLOUD-APP-SUBNET"
        set service "HTTPS" "SSH"
        set action accept
        set logtraffic all
        set comments "CHG-2291 approved {L11}; implemented {V14}"
    next
    edit 42
        set name "vendor-support-in"
        set srcaddr "{BU7}-REMOTE-SUPPORT"
        set dstaddr "CLOUD-MGMT"
        set service "SSH"
        set schedule "business-hours"
        set action accept
        set comments "temporary, remove after go-live ({L18} / {B7})"
    next
    edit 99
        set name "implicit-deny-log"
        set action deny
        set logtraffic all
    next
end
config vpn ipsec phase1-interface
    edit "ipsec-cloud-1"
        set remote-gw 203.0.113.77
        set proposal aes256-sha256
        set dhgrp 14
        set comments "tunnel {T4} to cloud, PSK held by {P14}"
    next
end
""", ["{BU3}", "{TU4}", "{T4}", "{P14}", "{TU5}", "{U13}", "{BL3}", "{BU7}", "{C7}", "{L11}", "{V14}", "{L18}",
      "{B7}"],
     ["firewall address", "subnet", "head office", "branch office", "requested by", "logtraffic", "business-hours",
      "implicit-deny-log"])

case("fw-ru-table", "firewall", "ru", "Russian rule table: object names with brand and site in Latin capitals, a requester column",
     "pravila-mse.txt", """
Правила межсетевого экрана, площадка {RT0} (выгрузка от 05.12.2026)

№ | Имя правила | Источник | Назначение | Порты | Действие | Запросил | Комментарий
1 | {RBU0}-OFFICE-TO-1C | NET-OFFICE-192.168.14.0/24 | SRV-{RBU0}-1C | TCP 1540-1541, 1560-1591 | Разрешить | {RL0} {RF0[0]}.{RN0[0]}. | основное правило для бухгалтерии
2 | SKLAD-{RTU1}-TO-WMS | NET-{RTU1}-10.60.20.0/24 | SRV-WMS-APP | TCP 8443 | Разрешить | {RL3} {RF3[0]}.{RN3[0]}. | терминалы сбора данных
3 | VPN-{RBU1}-SUPPORT | NET-{RBU1}-203.0.113.32/28 | SRV-{RBU0}-1C, SRV-WMS-APP | TCP 3389, 22 | Разрешить | {RL2} {RF2[0]}.{RN2[0]}. ({RC1}) | доступ подрядчика, до 31.01.2027
4 | MAIL-OUT | SRV-MAIL | Интернет | TCP 25, 587 | Разрешить | - |
5 | GUEST-WIFI | NET-GUEST | Локальная сеть | Любые | Запретить | {RL4} {RF4[0]}.{RN4[0]}. | по итогам проверки
6 | CLOUD-REPL | SRV-BACKUP | Облачное хранилище | TCP 443 | Разрешить | {RU0} | репликация резервных копий

Примечания:
- Правило 3 создано по служебной записке {RL2}а, согласовано с {RL4S}им.
- Объекты с префиксом {RBU0} переименовываются при переносе: вместо названия организации используется код площадки.
- Вопросы по выгрузке: {RF0} {RL0}, {RU0}@{D9}.
""", ["{RT0}", "{RBU0}", "{RL0}", "{RTU1}", "{RL3}", "{RBU1}", "{RL2}", "{RB1}", "{RL4}", "{RL4S}им", "{RL2}а",
      "{RU0}", "{RF0} {RL0}"],
     ["Имя правила", "Источник", "Действие", "Запросил", "Разрешить", "Запретить", "Локальная сеть",
      "Облачное хранилище"])

# ---------------------------------------------------------------------------------------------------------------
# network plans as text
# ---------------------------------------------------------------------------------------------------------------

case("net-de-sites", "network", "de", "German site list with town, street and number, carriers, contacts per site",
     "standortliste.txt", """
Standortliste und Anbindung, Stand November 2026

Nr  Standort           Anschrift                       Nutzung                       Mitarbeiter  Anbindung heute
1   {T2} Zentrale      {S2} 21, 21999 {T2}             Verwaltung, Rechenzentrum     310          2x Glasfaser 1 Gbit/s ({C8})
2   {T2} Lager Nord    {S0} 88, 21999 {T2}             Hochregallager                140          Richtfunk 300 Mbit/s zur Zentrale
3   {T1}               {S1} 5, 34999 {T1}              Vertriebsbüro                 25           VDSL 100 Mbit/s, IPsec
4   {T5}               Industriegebiet Ost, Halle 7    Umschlaglager (Tochter {C7})  60           MPLS 50 Mbit/s ({B8})

Geplante Anbindung an die Cloud
- Zentrale {T2}: Direktanbindung 1 Gbit/s über {B8}, Übergabe im Rechenzentrum, Kündigungsfrist der alten Leitung beachten.
- Lager Nord: bleibt über Richtfunk an der Zentrale, kein eigener Übergang.
- {T1}: IPsec zum Cloud-VPN-Gateway, Router wird getauscht.
- {T5}: MPLS bleibt, Zugriff auf die Cloud über die Zentrale.

Ansprechpartner je Standort
{T2}: {P22}, Tel. -140, {P23} (Lager Nord, Schichtleiter Technik)
{T1}: Büroleitung, Frau {L24}
{T5}: {P18}, spricht Englisch und Tschechisch
Leitungen und Verträge: {P26}, Einkauf
""", ["{T2}", "{S2}", "{C8}", "{S0}", "{T1}", "{S1}", "{T5}", "{C7}", "{B8}", "{P22}", "{P23}", "{L24}", "{P18}",
      "{P26}"],
     ["Standortliste", "Anschrift", "Zentrale", "Hochregallager", "Vertriebsbüro", "Richtfunk", "Kündigungsfrist",
      "Schichtleiter"])

case("net-en-wan-links", "network", "en", "English WAN overview: links between named sites, invented carriers, notes of a call",
     "wan-as-is.txt", """
WAN overview - as-is (prepared for the cloud connectivity workshop)

Sites
  HQ       {T3}, {S3} 7               core switches, internet breakout, firewall pair
  DC-EU    {T2} distribution centre   warehouse systems, 2 racks in the cage of {C6}
  OFFICE   {T4} sourcing office       12 users, no servers

Links
  ID        A-end     B-end     Type            Bandwidth   Provider         Contract end
  WAN-001   {T3}      {T2}      MPLS            200 Mbit/s  {C8}             2027-09-30
  WAN-002   {T3}      {T2}      Internet VPN    100 Mbit/s  {B8} (backup)    2027-09-30
  WAN-003   {T3}      {T4}      SD-WAN overlay  50 Mbit/s   local DSL        monthly
  WAN-004   {T3}      Cloud     Direct Connect  1 Gbit/s    to be ordered    -

Routing
  BGP AS 64512 at {T3}, AS 64513 at {T2}. The carrier hands over a default route and the {T2} prefixes 10.22.0.0/16.
  Static route for 10.24.8.0/24 ({T4}) on the HQ firewall.

Notes from the call with the provider
  {P20} ({B8}, account manager) confirmed that a second MPLS port at {T3} takes 45 working days.
  {L20} also offered a cloud on-ramp in the carrier hotel, quote to follow by Friday.
  Circuit IDs are in the portal; login is with {P25}, who is the only named contact on the {B4} side.
  Cross-connect in the cage needs a letter of authorisation signed by {F9[0]}. {L9}.
""", ["{T3}", "{S3}", "{T2}", "{C6}", "{T4}", "{C8}", "{B8}", "{P20}", "{L20}", "{P25}", "{B4}", "{L9}"],
     ["Bandwidth", "Provider", "Contract end", "Routing", "distribution centre", "sourcing office",
      "Direct Connect", "carrier hotel"])

case("net-de-control", "network", "de", "control: a German VLAN plan with capitalised nouns and vendor names, no name",
     "vlan-plan.txt", """
VLAN-Plan Hauptstandort (Entwurf, Version 0.4)

VLAN   Name             Subnetz            Gateway        Zweck
10     Verwaltung       10.10.10.0/24      10.10.10.1     Arbeitsplätze Verwaltung und Buchhaltung
20     Fertigung        10.10.20.0/23      10.10.20.1     Maschinensteuerung, Siemens SIMATIC
30     Lager            10.10.30.0/24      10.10.30.1     Handscanner, Etikettendrucker von Zebra
40     Telefonie        10.10.40.0/24      10.10.40.1     Cisco IP-Telefone, Anlage im Technikraum
50     Drucker          10.10.50.0/24      10.10.50.1     Multifunktionsgeräte
60     Gäste            172.20.60.0/24     172.20.60.1    WLAN für Besucher, nur Internet
90     Server           10.10.90.0/24      10.10.90.1     VMware-Cluster, Dateiserver
99     Management       10.10.99.0/24      10.10.99.1     Switche, Firewall, iLO und iDRAC
100    Transfer Cloud   10.10.100.0/29     10.10.100.1    Übergabe an den Cloud-Router

Hinweise
- Der Kernswitch (Aruba) routet zwischen den Netzen, die Firewall von Fortinet filtert nur Richtung Internet und Cloud.
- Die Fertigung bekommt eine eigene Zone. Der Werkleiter möchte, dass kein Arbeitsplatz der Verwaltung die Steuerungen erreicht.
- Für die Telefonie gilt Dienstgüte nach Klasse Sprache, Markierung EF.
- Zeitserver und Namensauflösung stehen im Servernetz. Die Gäste nutzen öffentliche Resolver.
- Der Netzwerkadministrator und der Sicherheitsbeauftragte geben den Plan gemeinsam frei, danach Umsetzung im Wartungsfenster am Wochenende.
""", [],
     ["Verwaltung", "Fertigung", "Telefonie", "Buchhaltung", "Kernswitch", "Werkleiter", "Sicherheitsbeauftragte",
      "Etikettendrucker"])

case("net-ru-sites", "network", "ru", "Russian description of sites and links: town, street, carrier, responsible people",
     "shema-seti.txt", """
Схема сети: площадки и каналы связи (текстовое описание к рисунку 3)

Площадки
1. Центральный офис: г. {RT0}, ул. {RS0}, д. 18. Серверная на 4 этаже, 6 стоек, ядро сети на коммутаторах Cisco Catalyst.
2. Склад: пос. {RT1}, территория логистического парка, строение 2. Один шкаф, маршрутизатор MikroTik, терминалы сбора данных.
3. Дочернее общество {RC1}: арендует этаж в том же здании в {RT0}е, своя подсеть.

Каналы связи
Канал                  Тип                       Скорость     Оператор            Примечание
{RT0} - {RT1}          L2 VPN                    100 Мбит/с   {RB2}               основной
{RT0} - {RT1}          IPsec через Интернет      50 Мбит/с    местный оператор    резервный
{RT0} - Облако         Выделенное подключение    1 Гбит/с     {RB2}               заказано, срок 6 недель
{RT1} - Облако         через центральный офис    -            -                   отдельного канала нет

Адресация
Офис: 192.168.14.0/24 (пользователи), 192.168.15.0/24 (серверы). Склад: 10.60.20.0/24. Облако: 10.60.12.0/22.

Ответственные
За ядро сети и межсетевой экран отвечает {RL0} {RF0} {RN0}. За оборудование склада: {RL3} {RF3[0]}.{RN3[0]}., на время её отпуска {RL2}.
Менеджер оператора {RB2}: {RF4} {RL4}, заявки на изменение канала подаются через него.
""", ["{RT0}", "{RS0}", "{RT1}", "{RB1}", "{RB2}", "{RL0} {RF0} {RN0}", "{RL3}", "{RL2}", "{RF4} {RL4}"],
     ["Схема сети", "Площадки", "Центральный офис", "Серверная", "Каналы связи", "Оператор",
      "Выделенное подключение", "Ответственные"])

# ---------------------------------------------------------------------------------------------------------------
# statements of work, offers and contracts
# ---------------------------------------------------------------------------------------------------------------

case("sow-de-contract", "sow", "de", "German frame contract: parties with addresses, an introduced abbreviation, signatories",
     "rahmenvertrag.txt", """
Rahmenvertrag über Cloud-Migrationsleistungen

zwischen

{C0}, {S0} 14, 97999 {T0}, eingetragen beim Amtsgericht {T0} unter HRB 99142, vertreten durch die Geschäftsführerin Dr. {P3}
- nachfolgend "{ACR0}" oder "Auftraggeber" -

und

{C5}, {S1} 5, 34999 {T1}, vertreten durch den Geschäftsführer {P26}
- nachfolgend "Auftragnehmer" -

§ 1 Vertragsgegenstand
Der Auftragnehmer plant die Migration der in Anlage 1 genannten Systeme der {ACR0} in eine Public Cloud und führt sie durch. Der Betrieb nach der Migration ist nicht Gegenstand dieses Vertrags.

§ 2 Ansprechpartner
Projektleiter des Auftraggebers ist Herr {P0}, sein Stellvertreter Herr {P4}. Projektleiter des Auftragnehmers ist Herr {P5}. Ein Wechsel ist dem anderen Vertragspartner in Textform anzuzeigen.

§ 3 Vergütung
Die Leistungen werden nach Aufwand zu den Tagessätzen der Anlage 2 vergütet. Reisekosten zum Standort {T0} sind mit den Tagessätzen abgegolten.

§ 4 Vertraulichkeit und Datenschutz
Die Parteien schließen eine Vereinbarung zur Auftragsverarbeitung nach Art. 28 DSGVO. Unterauftragnehmer ist die {C7} für Leistungen der Netzwerktechnik.

§ 5 Laufzeit
Der Vertrag beginnt am 01.01.2027 und endet am 31.12.2028.

{T0}, den ____________                    {T1}, den ____________

______________________                    ______________________
Dr. {F3} {L3}                             {F26} {L26}
{B0}                                      {B5}
""", ["{C0}", "{S0}", "{T0}", "{P3}", "{ACR0}", "{C5}", "{S1}", "{T1}", "{P26}", "{P0}", "{P4}", "{P5}", "{C7}",
      "{B0}", "{B5}"],
     ["Rahmenvertrag", "Amtsgericht", "Auftraggeber", "Geschäftsführer", "Vertragsgegenstand", "Projektleiter",
      "Tagessätzen", "Auftragsverarbeitung"])

case("sow-en-statement", "sow", "en", "English statement of work in markdown: parties, an introduced abbreviation, key personnel, signatories",
     "sow-03.md", """
# Statement of Work No. 3: Cloud Landing Zone and Pilot Migration

This Statement of Work ("SOW") is entered into under the Master Services Agreement dated 14 September 2026 between **{C4}**, {S3} 7, {T3} ("Customer" or "{ACR4}") and **{C5}**, {S1} 5, {T1}, Germany ("Supplier").

## 1. Scope
Supplier will design and build a landing zone in the Customer's cloud tenant and migrate up to 25 pilot workloads from the {T3} data centre.

## 2. Deliverables
| ID | Deliverable | Acceptance by |
|----|-------------|---------------|
| D1 | High-level design | {P9}, Chief Information Officer |
| D2 | Terraform code and pipeline | {P8}, Head of Platform Engineering |
| D3 | Migration runbook and cutover plan | {P8} |
| D4 | Handover workshop | {ACR4} Service Desk lead |

## 3. Key personnel
Supplier: {P16} (Engagement Lead), {P12} (Lead Architect), {P21} (Service Delivery Manager). Supplier may replace key personnel only with {ACR4}'s written consent.
Customer: {P10} (Information Security Officer) is the single point of contact for security approvals.

## 4. Assumptions
- Customer provides VPN access and named accounts within five Business Days.
- The carrier ({C8}) delivers the Direct Connect circuit before the pilot.

## 5. Fees
Fixed fee of EUR 184,000, invoiced by milestone. Travel to {T3} is charged at cost.

Signed for the Customer: {F9} {L9}, {T3}, ____ December 2026
Signed for the Supplier: {F26} {L26}, Managing Director, {T1}
""", ["{C4}", "{S3}", "{T3}", "{ACR4}", "{C5}", "{S1}", "{T1}", "{P9}", "{P8}", "{P16}", "{P12}", "{P21}", "{P10}",
      "{C8}", "{P26}"],
     ["Statement of Work", "Master Services Agreement", "Customer", "Supplier", "Deliverable", "Lead Architect",
      "Business Days", "Managing Director"])

case("sow-ru-contract", "sow", "ru", "Russian contract: legal forms, names in the genitive after 'in the person of', signatures",
     "dogovor-47.txt", """
ДОГОВОР № 47/2026
на оказание услуг по переносу информационных систем в облачную инфраструктуру

г. {RT0}                                                        «01» декабря 2026 г.

Общество с ограниченной ответственностью «{RB0}» (далее {RC0}), именуемое в дальнейшем «Заказчик», в лице генерального директора {RL4S}ого {RF4}а {RN4}а, действующего на основании Устава, с одной стороны, и Акционерное общество «{RB1} Интеграция» ({RC1}), именуемое в дальнейшем «Исполнитель», в лице директора по проектам {RL2}а {RF2}а {RN2}а, действующего на основании доверенности № 12 от 10.01.2026, с другой стороны, заключили настоящий Договор о нижеследующем.

1. Предмет договора
1.1. Исполнитель обязуется выполнить обследование, проектирование и перенос информационных систем Заказчика согласно Техническому заданию (Приложение № 1), а Заказчик обязуется принять и оплатить услуги.
1.2. Место оказания услуг: г. {RT0}, ул. {RS0}, д. 18, а также склад Заказчика в пос. {RT1}.

2. Ответственные лица
2.1. От Заказчика: начальник отдела информационных технологий {RL0} {RF0} {RN0}, тел. +7 (999) 555-01-42.
2.2. От Исполнителя: руководитель проекта {RL3} {RF3} {RN3}. Замена руководителя проекта согласуется с {RL0}ом {RF0[0]}. {RN0[0]}. письменно.

3. Стоимость и порядок расчётов
3.1. Стоимость услуг составляет 4 850 000 (четыре миллиона восемьсот пятьдесят тысяч) рублей, НДС не облагается.
3.2. Оплата производится по этапам в течение 10 банковских дней после подписания Акта.

Подписи сторон
Заказчик: {RC0}                                   Исполнитель: {RC1}
_____________ / {RF4[0]}. {RN4[0]}. {RL4} /                _____________ / {RF2[0]}. {RN2[0]}. {RL2} /
""", ["{RB0}", "{RL4S}ого", "{RB1}", "{RL2}а", "{RT0}", "{RS0}", "{RT1}", "{RL0} {RF0} {RN0}", "{RL3} {RF3} {RN3}",
      "{RL0}ом", "{RL4}", "{RL2}", "{RL3}"],
     ["ДОГОВОР", "Заказчик", "Исполнитель", "Устава", "Предмет договора", "Техническому заданию",
      "Ответственные лица", "Подписи сторон"])

case("sow-en-control", "sow", "en", "control: a technical annex template with capitalised roles and service names, no name",
     "annex-b-template.txt", """
Annex B - Technical Scope and Responsibilities (template, no customer data)

B.1 Services in scope
The Provider designs, builds and documents the following building blocks:
- Landing Zone with a hub and spoke network, Virtual Private Cloud peering and a central NAT Gateway
- Identity integration with Microsoft Entra ID, including Conditional Access for administrators
- Backup with Cloud Backup and Recovery, retention as defined by the Customer
- Monitoring with Cloud Eye and forwarding of audit trails to the Customer's Splunk instance
- Migration of virtual machines from VMware vSphere with the Server Migration Service

B.2 Roles
Role                       Party      Responsibility
Project Manager            Provider   plan, reporting, risk register
Solution Architect         Provider   target design, sizing, reviews
Migration Engineer         Provider   replication, cutover, rollback
Service Owner              Customer   acceptance of each wave
Network Engineer           Customer   firewall changes, routing on premises
Data Protection Officer    Customer   approval of the data processing agreement

B.3 Out of scope
Application changes, licence procurement for Oracle Database and SAP NetWeaver, end user training, operation after Early Life Support.

B.4 Service levels during the project
Severity One incidents caused by a migration step are answered within one hour on Business Days between 08:00 and 18:00 Central European Time. The Steering Committee meets monthly; the Change Advisory Board of the Customer approves every cutover.

B.5 Acceptance
Each Deliverable is accepted when the tests of the Test Plan pass and the Service Owner signs the Acceptance Certificate. Silence for ten Business Days counts as acceptance.
""", [],
     ["Landing Zone", "Conditional Access", "Solution Architect", "Migration Engineer", "Service Owner",
      "Data Protection Officer", "Early Life Support", "Acceptance Certificate"])

case("sow-de-offer", "sow", "de", "German offer letter: address block, salutation, a price table, team and two signatories",
     "angebot-1187.txt", """
Angebot Nr. AN-2026-1187
Cloud-Readiness-Analyse und Migrationskonzept

An:
{C2}
z. Hd. Frau {P6}
{S1} 3
34999 {T1}

Ihr Zeichen: Anfrage vom 12.11.2026, Herr {L2}
Unser Zeichen: {F5[0]}{L5[0]}-1187

Sehr geehrte Frau {L6},

vielen Dank für Ihre Anfrage und das Gespräch mit Ihnen und Herrn {L2} am 19.11. in {T1}. Gern bieten wir Ihnen folgende Leistungen an.

Pos.  Leistung                                       Menge     Einzelpreis     Gesamt
1     Bestandsaufnahme (Server, Speicher, Netz)      6 Tage    1.280,00 EUR    7.680,00 EUR
2     Bewertung der Anwendungen, Workshop vor Ort    4 Tage    1.280,00 EUR    5.120,00 EUR
3     Migrationskonzept und Kostenvergleich          8 Tage    1.420,00 EUR    11.360,00 EUR
4     Ergebnispräsentation vor der Klinikleitung     1 Tag     1.420,00 EUR    1.420,00 EUR
                                                     Summe netto               25.580,00 EUR

Ihr Team
Projektleitung: {P5}. Architektur: {P12}. Für Fragen zum Datenschutz steht Ihnen unsere Datenschutzbeauftragte, Frau {L15}, zur Verfügung.

Rahmenbedingungen
- Die Leistungen erbringen wir überwiegend remote, die Workshops in {T1}.
- Voraussetzung ist ein lesender Zugang zum vCenter und zur CMDB.
- Das Angebot ist gültig bis 31.01.2027. Es gelten unsere Allgemeinen Geschäftsbedingungen.

Mit freundlichen Grüßen
{C5}

i. V. {P24}                    ppa. {P26}
Leiterin Vertrieb              Prokurist
""", ["{C2}", "{P6}", "{S1}", "{T1}", "{L2}", "{L6}", "{P5}", "{P12}", "{L15}", "{C5}", "{P24}", "{P26}"],
     ["Angebot", "Migrationskonzept", "Bestandsaufnahme", "Kostenvergleich", "Klinikleitung", "Projektleitung",
      "Datenschutzbeauftragte", "Prokurist"])

# ---------------------------------------------------------------------------------------------------------------
# hard but fair
# ---------------------------------------------------------------------------------------------------------------

case("hard-de-handover", "hard", "de", "German handover note: names in capitals, Surname, Firstname, a possessive, a compound with a name, a name split by a line break, a path and a URL",
     "uebergabeprotokoll.txt", r"""
ÜBERGABEPROTOKOLL SERVERRAUM

ERSTELLT VON: {LU4}, {FU4}
GEPRÜFT: {LU0}, {F0[0]}.
VERTEILER: {F1[0]}. {L1}; {F22[0]}.{L22}; Dr. {LU3}

1. Zugang
Der Schlüssel zum Serverraum liegt bei Frau {L1}s Vertretung am Empfang. {L4}s Transponder bleibt bis Monatsende aktiv, danach übernimmt die {B5}-Hotline die Fernwartung.

2. Offene Arbeiten
Die USV-Batterien hat noch der {L0}-Trupp aus der Haustechnik bestellt (Lieferschein bei {F0}
{L0} im Büro). Das Patchfeld in Schrank 3 ist laut {L22} neu beschriftet, die Liste liegt unter
\\fs01\IT\Uebergabe\{A4}\patchfeld_{TL0}.xlsx und zusätzlich im Wiki unter
https://wiki.{D0}/display/IT/Uebergabe+{A22}.

3. Lieferanten
Klimaanlage: Wartung durch die Firma {B6}, der {B6}-Techniker kommt quartalsweise. Für die {T0}er Leitung ist {C8} zuständig, die Störungsnummer klebt am Schrank.

4. Unterschriften
Übergeben: {F4[0]}. {L4}          Übernommen: {L22}, {F22[0]}.
{T0}, 11.12.2026
""", ["{LU4}", "{LU0}", "{L1}", "{L22}", "{LU3}", "{L4}", "{B5}", "{L0}", "{A4}", "{TL0}", "{BL0}", "{A22}", "{B6}",
      "{T0}", "{C8}"],
     ["ÜBERGABEPROTOKOLL", "VERTEILER", "Transponder", "Fernwartung", "Haustechnik", "Patchfeld", "Klimaanlage",
      "Unterschriften"])

case("hard-en-paths-urls", "hard", "en", "English notes: names in Windows paths and URLs, possessives, initials, a name split by a line break, a surname in capitals",
     "notes-not-in-cmdb.txt", r"""
Notes for the migration team - things that are not in the CMDB

1) Home drives (file server in {T3}). The old profiles live under {PROFILES}\{V8}, {PROFILES}\{U9} and {PROFILES}\_archive\{L10}_{F10}. {L8}'s profile is 96 GB because of PST files; {F9}'s is redirected to OneDrive already.

2) Scripts. Nightly export is C:\Scripts\{BL1}\export_{TL3}.ps1, written by {F10[0]}. {L10} years ago. It mails the result to {U9}@{D1} and uploads a copy to https://files.{D1}/dropbox/{V8}/nightly/. Do not change the path, the {B1}-ERP import depends on it.

3) Sharepoint. The project site is https://{BL1}.sharepoint.example/sites/{TL3}-warehouse/{F21}%20{L21}/handover.docx (yes, the folder is named after a person). Owner of the site collection: {LU9}, {FU9}.

4) Printers. The label printer queue \\prn01\{TL3}-dock3 was set up by a contractor; for the driver ask Mr {F20}
{L20} of {C6}.

5) Sign-off. Change record CHG0031404 was approved by {F10[0]}.{L10[0]}. and {F9[0]}. {L9}; the PDF is at /srv/share/changes/2026/{A9}_approval_signed.pdf.

6) Miscellaneous. {LU25} (all caps in the badge system) still has a door badge for the server room. "{L8}-style" naming (srv + two digits) is used for anything built before 2020; newer hosts follow the convention in the Platform Handbook.
""", ["{T3}", "{V8}", "{U9}", "{L10}", "{L8}", "{F9}", "{BL1}", "{TL3}", "{B1}", "{L21}", "{LU9}", "{L20}", "{C6}",
      "{L9}", "{A9}", "{LU25}"],
     ["Home drives", "profiles", "OneDrive", "Nightly export", "Sharepoint", "label printer", "Miscellaneous",
      "Platform Handbook"])

case("hard-ru-declined", "hard", "ru", "Russian memo: surnames in five case forms, in capitals, with initials before and after, Latin logins, a path, a name split by a line break",
     "sluzhebnaya-zapiska.txt", r"""
Служебная записка
о порядке передачи дел по инфраструктуре

Кому: генеральному директору {RL4S}ому {RF4[0]}. {RN4[0]}.
От: начальника отдела ИТ {RL0}а {RF0[0]}. {RN0[0]}.

В связи с уходом в отпуск прошу утвердить следующий порядок.

1. На время моего отсутствия обязанности исполняет {RLU2} {RF2[0]}. {RN2[0]}. Доступ администратора домена у {RL2}а уже есть, пароли от систем хранения переданы {RL2}у лично под подпись.

2. Вопросы по складской системе решаются с {RL3S}ой {RF3[0]}. {RN3[0]}.; без согласования с {RL3S}ой перезагружать сервер базы данных запрещено. О {RL3S}ой и её группе см. приложение 2.

3. Договор с подрядчиком ({RC1}) ведёт {RF1[0]}. {RN1[0]}. {RL1}. С {RL1} же согласуются все счета. Специалисты «{RB1}а» работают удалённо, их учётные записи: {RU2}_ext, {RX4}.b.

4. Резервные копии лежат в каталоге \\backup01\{RBL0}\{RX0}\ и в облачном хранилище по адресу https://obs.cloud.example/{RBL0}-backup/{RTL1}/. Отчёт о проверке копий подписан {RL4S}им
{RF4}ом {RN4}ем 28.11.2026.

5. Телефон дежурного в {RT0}е: 2-14, на складе в {RT1}: 3-07.

{RL0} {RF0[0]}. {RN0[0]}.                                   11.12.2026
С записью ознакомлены: {RL2} ______  {RL3} ______  {RL1} ______
""", ["{RL4S}ому", "{RL0}а", "{RLU2}", "{RL2}а", "{RL2}у", "{RL3S}ой", "{RL1}", "{RB1}", "{RU2}", "{RX4}", "{RBL0}",
      "{RX0}", "{RTL1}", "{RL4S}им", "{RT0}", "{RT1}", "{RL0}", "{RL2}", "{RL3}"],
     ["Служебная записка", "директору", "начальника отдела", "обязанности", "администратора домена",
      "складской системе", "Резервные копии", "подрядчиком"])
