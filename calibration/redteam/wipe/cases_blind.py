"""The blind second pack of the wipe red team.

Written on 2026-12-23 without a view of the rules, the word lists or the code of the wipe: the cases look the way
the material of an IT migration or a cloud presales project looks and are not shaped by what the tool knows.
Every name is invented and comes from tests/fixtures.py by reference, none stands in this file.
CASES holds one dict per case (id, carrier, values, keep, build), META the kind and the language of each id.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402

_GERMAN = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
_TURKISH = {"ü": "u", "ö": "o", "Ü": "U", "Ö": "O", "ğ": "g", "ş": "s", "ç": "c", "Ç": "C", "ı": "i"}


def _ascii(word, turkish=False):
    """The spelling a login or a host name gives a name."""
    table = dict(_GERMAN, **_TURKISH) if turkish else _GERMAN
    return "".join(table.get(ch, ch) for ch in word)


# N: short key -> name. Persons: p full, f first, l surname, k surname without its particle, r "surname, first",
# i initial and surname, u login first.last, s login initial and surname, a surname as a login writes it,
# L and P in capitals, lo in lower case. Persons 1-10 are the meeting people, 11-14 other fixture people, 15-44 the blind block.
N = {}
_PEOPLE = (list(zip(fx.MEETING_FIRSTS, fx.MEETING_LASTS))
           + [(fx.SECOND_FIRST, fx.SECOND_LAST), (fx.OWNER_FIRST, fx.OWNER_LAST),
              (fx.UNLISTED_FIRSTS[0], fx.COMPOUND_SURNAMES[0]), (fx.UNLISTED_FIRSTS[1], fx.COMPOUND_SURNAMES[1])]
           + list(zip(fx.BLIND_FIRSTS, fx.BLIND_LASTS)))
for _n, (_f, _l) in enumerate(_PEOPLE, 1):
    _tr = 28 <= _n <= 30
    _a = _ascii(_l, _tr).lower().replace(" ", "")
    N.update({"p%d" % _n: _f + " " + _l, "f%d" % _n: _f, "l%d" % _n: _l, "k%d" % _n: _l.split()[-1],
              "r%d" % _n: _l + ", " + _f, "i%d" % _n: _f[0] + ". " + _l,
              "u%d" % _n: _ascii(_f, _tr).lower() + "." + _a, "s%d" % _n: _ascii(_f, _tr)[0].lower() + _a,
              "a%d" % _n: _a, "L%d" % _n: _l.upper(), "P%d" % _n: (_f + " " + _l).upper(),
              "lo%d" % _n: (_f + " " + _l).lower()})

# companies: co full name, b brand, B brand in capitals, bl brand in lower case, d domain, ac abbreviation
_COMPANIES = list(fx.MEETING_COMPANIES) + [fx.SECOND_COMPANY] + list(fx.BLIND_COMPANIES)
_BRANDS = list(fx.MEETING_BRANDS) + [fx.SECOND_COMPANY.split()[0]] + list(fx.BLIND_BRANDS)
for _n, (_c, _b) in enumerate(zip(_COMPANIES, _BRANDS), 1):
    N.update({"co%d" % _n: _c, "b%d" % _n: _b, "B%d" % _n: _b.upper(), "bl%d" % _n: _b.lower()})
N.update({"d1": fx.MEETING_DOMAINS[0], "d2": fx.MEETING_DOMAINS[1]})
for _n, _d in enumerate(fx.BLIND_DOMAINS, 6):
    N["d%d" % _n] = _d
for _n, _x in enumerate(fx.BLIND_ACRONYMS, 6):
    N["ac%d" % _n] = _x

# places: t name, T in capitals, tl as a host name writes it; streets st
_PLACES = list(fx.MEETING_PLACES) + [fx.COMPOUND_PLACE] + list(fx.BLIND_PLACES)
for _n, _t in enumerate(_PLACES, 1):
    N.update({"t%d" % _n: _t, "T%d" % _n: _ascii(_t).upper(), "tl%d" % _n: _ascii(_t).lower()})
for _n, _s in enumerate(fx.BLIND_STREETS, 1):
    N["st%d" % _n] = _s
N["st7"] = fx.BLIND_ENGLISH_STREET


def _decline(last):
    """Genitive, dative and instrumental of a Russian surname."""
    if last.endswith("ая"):
        return (last[:-2] + "ой",) * 3
    if last.endswith("ко"):
        return (last,) * 3
    return last + "а", last + "у", last + "ым"


def _decline_first(first):
    """Genitive and dative of a Russian first name."""
    if first.endswith("й"):
        return first[:-1] + "я", first[:-1] + "ю"
    if first.endswith("я"):
        return first[:-1] + "и", first[:-1] + "е"
    return first[:-1] + "ы", first[:-1] + "е"


_LATIN = dict(zip("абвгдеёзийклмнопрстуфхцчшщъыьэюя",
                  ("a b v g d e e z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya").split()), ж="zh")


def _latin(word):
    """A Russian name in the Latin letters of a login."""
    return "".join(_LATIN.get(ch, ch) for ch in word.lower()).replace("_", "")


# Russian people: c full, cf first, cp patronymic, cl surname, cs short form, cn surname and initials,
# cg cd ci surname in the genitive, dative and instrumental, cfg cfd first name in the genitive and dative,
# cfp first name and patronymic, cpg cpd patronymic in the genitive and dative, ct surname as a login writes it,
# CL surname in capitals, clo cflo cglo surname, first name and genitive in lower case
for _n, (_f, _p, _l, _s) in enumerate(zip(fx.BLIND_CYRILLIC_FIRSTS, fx.BLIND_CYRILLIC_PATRONYMICS,
                                          fx.BLIND_CYRILLIC_LASTS, fx.BLIND_CYRILLIC_SHORTS), 1):
    _g, _d, _i = _decline(_l)
    _fg, _fd = _decline_first(_f)
    N.update({"c%d" % _n: _f + " " + _l, "cf%d" % _n: _f, "cp%d" % _n: _p, "cl%d" % _n: _l, "cs%d" % _n: _s,
              "cn%d" % _n: "%s %s. %s." % (_l, _f[0], _p[0]), "cg%d" % _n: _g, "cd%d" % _n: _d, "ci%d" % _n: _i,
              "cfg%d" % _n: _fg, "cfd%d" % _n: _fd, "cfp%d" % _n: _f + " " + _p, "ct%d" % _n: _latin(_l),
              "cpg%d" % _n: _p + "а" if _p.endswith("ч") else _p[:-1] + "ы",
              "cpd%d" % _n: _p + "у" if _p.endswith("ч") else _p[:-1] + "е",
              "CL%d" % _n: _l.upper(), "clo%d" % _n: _l.lower(), "cflo%d" % _n: _f.lower(),
              "cglo%d" % _n: _g.lower()})
for _n, (_b, _c) in enumerate(zip(fx.BLIND_CYRILLIC_BRANDS, fx.BLIND_CYRILLIC_COMPANIES), 1):
    N.update({"rb%d" % _n: _b, "rco%d" % _n: _c, "rblo%d" % _n: _b.lower()})
N.update({"rt1": fx.BLIND_CYRILLIC_PLACES[0], "rt2": fx.BLIND_CYRILLIC_PLACES[1],
          "rtp1": fx.BLIND_CYRILLIC_PLACES[0] + "е", "rtlo1": fx.BLIND_CYRILLIC_PLACES[0].lower(),
          "rst": fx.BLIND_CYRILLIC_STREET,
          "cx": fx.CYRILLIC_PERSON, "cxl": fx.CYRILLIC_PERSON.split()[1], "cxg": fx.CYRILLIC_GENITIVE,
          "rs": fx.SPEECH_RUSSIAN_SURNAME, "rsg": fx.SPEECH_RUSSIAN_SURNAME + "а"})
for _n, (_f, _l) in enumerate(zip(fx.SPEECH_CYRILLIC_FIRSTS, fx.SPEECH_CYRILLIC_LASTS), 1):
    N.update({"sc%d" % _n: _f + " " + _l, "scf%d" % _n: _f, "scl%d" % _n: _l})

CASES = []
META = {}   # id -> (kind, language); a case with no values is a harmless control


def case(cid, kind, lang, carrier, filename, text, values, keep):
    """Add one case. `values` is a string of keys of N, `text` a template with those keys, `keep` literal terms."""
    body = text.lstrip("\n").format(**N)

    def build(inbox, _name=filename, _body=body):
        path = Path(inbox) / _name
        path.write_text(_body, encoding="utf-8")
        return path

    CASES.append({"id": cid, "carrier": carrier,
                  "values": list(dict.fromkeys(N[key] for key in values.split())),   # each value once
                  "keep": [term.format(**N) for term in keep], "build": build})
    META[cid] = (kind, lang)


# ---------------------------------------------------------------------------------------------------------------
# mails
# ---------------------------------------------------------------------------------------------------------------

case("mail-de-cutover-signature", "mail", "de", "German mail, headers and signature block", "mail-cutover-sap.eml", """
Von: {p15} <{u15}@{d6}>
An: {p3} <{u3}@{d2}>
Cc: {p18} <{u18}@{d6}>
Betreff: AW: Migration SAP-Landschaft, Termin Cutover
Datum: Di, 08.12.2026 16:42

Hallo Herr {l3},

vielen Dank für den Entwurf des Runbooks. Aus unserer Sicht fehlen noch zwei Punkte:
1. Der Export der Oracle-Datenbank (ca. 1,8 TB) dauert laut Frau {l18} rund 14 Stunden, das Wartungsfenster
   am Samstag reicht dafür nicht.
2. Die Firewall-Freischaltung für Port 3299 (SAProuter) ist noch nicht beantragt.

Bitte passen Sie den Zeitplan an. Der Lenkungsausschuss tagt am 15.12.

Mit freundlichen Grüßen
{p15}
Leiter IT-Infrastruktur

{co6}
{st1} 14, 48999 {t4}
Tel. +49 555 0100-212
Geschäftsführer: {p42}, Amtsgericht {t4} HRB 99123
""", "p15 u15 p3 u3 l3 p18 l18 co6 d6 d2 st1 t4 p42",
     ["Runbooks", "Oracle-Datenbank", "Wartungsfenster", "SAProuter", "Lenkungsausschuss", "Leiter IT-Infrastruktur",
      "Amtsgericht"])

case("mail-en-quoted-reply", "mail", "en", "English reply with a quoted original", "re-landing-zone-design.txt", """
From: {p21} <{u21}@{d7}>
To: {p1} <{u1}@{d2}>
Subject: RE: Landing zone design, open questions
Date: Thu, 3 Dec 2026 09:17:44 +0000

Hi {f1},

Thanks, that helps. Two things from our side:
- {l23} confirmed that the Direct Connect order is with procurement, expected lead time 6 weeks.
- We cannot use 10.64.0.0/14 for the VPC, it overlaps with the warehouse network in {t10}.

Can you send the revised CIDR plan by Friday?

Regards,
{f21}

{p21} | Head of Cloud Platform | {co7}
Unit 4, 22 {st7}, {t10} | +44 5550 100 311

On Wed, 2 Dec 2026 at 17:05, {p1} <{u1}@{d2}> wrote:
> Hi {f21},
> attached the draft with three subnets per availability zone and a shared NAT gateway.
> {f8} from our network team will join the call on Monday.
> Best, {f1}
""", "p21 u21 p1 u1 l23 t10 co7 d7 d2 st7",
     ["Direct Connect", "procurement", "CIDR plan", "Head of Cloud Platform", "availability zone", "NAT gateway",
      "Regards"])

case("mail-ru-signature", "mail", "ru", "Russian mail with a signature and patronymics", "pismo-perenos-srokov.txt", """
От: {c1} <{u25}@{d13}>
Кому: {c2}
Копия: {cn5}
Тема: Перенос сроков миграции почтового сервера

{cf2} {cp2}, добрый день!

По итогам вчерашнего созвона: перенос Exchange 2016 в облако сдвигается на две недели. Причина - не готов
канал связи между площадкой в {rtp1} и дата-центром. Провайдер обещает включить L2 VPN до 18 декабря.

Прошу согласовать новое окно работ с {cfp5} и подтвердить, что резервные копии за ноябрь проверены.

С уважением,
{c1}
Руководитель отдела инфраструктуры
{rco1}
г. {rt1}, ул. {rst}, д. 7, офис 312
тел. +7 (555) 010-22-33, доб. 114
""", "c1 u25 c2 cn5 cl5 cfp5 cfp2 rt1 rco1 rb1 rst d13",
     ["Exchange 2016", "облако", "дата-центром", "L2 VPN", "Руководитель отдела инфраструктуры", "Провайдер",
      "резервные копии"])

case("mail-de-forward-chain", "mail", "de", "forwarded German chain, three hops", "wg-leitung-standort.txt", """
-----Ursprüngliche Nachricht-----
Von: {p36}
Gesendet: Montag, 30. November 2026 08:03
An: {p37}; {p38}
Betreff: WG: Störung Standortleitung, Ticket 4471902

Zur Info, siehe unten. {f38}, kannst du bitte beim Provider nachhaken?

Gruß {f36}

-----Ursprüngliche Nachricht-----
Von: Service Desk {co13} <noc@{d13}>
Gesendet: Sonntag, 29. November 2026 23:51
An: {l36}, {f36}
Betreff: Störung Standortleitung, Ticket 4471902

Sehr geehrter Herr {l36},

die MPLS-Anbindung Ihres Standorts {t5} (Leitungs-ID ETH-0042-7781) ist seit 22:14 Uhr gestört.
Ursache ist ein Faserbruch im Zuführungsnetz. Die Entstörung ist für Montag 10:00 Uhr geplant.
Bis dahin läuft der Verkehr über den LTE-Backup am Router.

Mit freundlichen Grüßen
Ihr Network Operations Center
""", "p36 p37 p38 l36 co13 b13 d13 t5",
     ["Ursprüngliche Nachricht", "Service Desk", "MPLS-Anbindung", "Faserbruch", "Entstörung", "LTE-Backup",
      "Network Operations Center", "Leitungs-ID"])

case("mail-en-out-of-office", "mail", "en", "English out-of-office note with deputies", "auto-reply.txt", """
Subject: Automatic reply: Storage sizing for the DR site

Thank you for your message. I am out of the office until Monday 11 January 2027 with no access to email.

For anything about the backup migration or the Veeam licences please contact {p24}
({u24}@{d11}, +44 5550 100 728). For purchase orders and invoices please contact
{p22} in Finance. Urgent production incidents go to the Service Desk on extension 4000.

Your message has not been forwarded.

Kind regards
{p23}
Infrastructure Architect
{co11}, {t10} office
""", "p23 p24 u24 p22 d11 co11 b11 t10",
     ["Automatic reply", "Storage sizing", "DR site", "Veeam", "Finance", "Service Desk", "Infrastructure Architect",
      "Kind regards"])

case("mail-de-abwesenheit", "mail", "de",
     "German absence note, deputy with a hyphenated surname", "abwesenheit.txt", """
Betreff: Automatische Antwort: Angebot Cloud-Migration, Rückfragen

Guten Tag,

ich bin bis einschließlich 06.01.2027 nicht im Büro. Ihre Nachricht wird nicht weitergeleitet.

In dringenden Fällen wenden Sie sich bitte an meine Vertretung:
- Netzwerk und Firewall: Herr {l40}, Durchwahl -417
- Server, Storage und Backup: Frau {p41}, Durchwahl -422
- Vertrag und Bestellung: Einkauf, einkauf@{d9}

Ich wünsche Ihnen schöne Feiertage.

Freundliche Grüße
i. A. {p39}
Teamleitung Rechenzentrum
{co9}
""", "l40 p41 p39 d9 co9 b9",
     ["Automatische Antwort", "Vertretung", "Durchwahl", "Netzwerk und Firewall", "Einkauf", "Feiertage",
      "Teamleitung Rechenzentrum"])

case("mail-ru-forwarded", "mail", "ru", "Russian forwarded message, names in oblique cases", "fwd-dostup-vpn.txt", """
-------- Пересылаемое сообщение --------
От кого: {cn3}
Кому: служба поддержки
Тема: FW: доступ по VPN для подрядчика

Коллеги, добрый день.

Пересылаю запрос от {cg1}. Нужно открыть доступ по VPN для инженера подрядчика, {cfg5} {cg5},
с 14 по 25 декабря. Доступ только к тестовому контуру: подсеть 10.20.40.0/24, порты 22 и 443.
Учётную запись прошу создать по шаблону, срок действия - до конца работ.

Заявку согласовала {cf6} {cp6} {cl6}, начальник отдела информационной безопасности.
Если будут вопросы по маршрутизации, пишите {cd1} напрямую.

Спасибо!
{cf3}
""", "cn3 cl3 cg1 cg5 cl6 cd1",
     ["Пересылаемое сообщение", "служба поддержки", "подрядчика", "тестовому контуру", "подсеть", "Учётную запись",
      "информационной безопасности", "VPN"])

case("mail-mixed-de-en", "mail", "mixed", "German mail quoting an English vendor answer", "aw-support-case.txt", """
Von: {p19}
An: {p9}
Betreff: AW: Support case 2211-8840, vSAN resync

Hallo Frau {l9},

anbei die Antwort vom Hersteller, ich habe sie unten eingefügt. Kurzfassung: Das Resync nach dem Hosttausch
ist normal, wir sollen den Cluster bis morgen früh nicht anfassen. Herr {l17} überwacht das heute Nacht.

Viele Grüße aus {t6}
{p19}

---
> Hello Mr. {l19},
> the resync of 3.4 TB on host esx-07 is expected after a disk group rebuild. Please do not put any
> further host into maintenance mode until the Resyncing Objects view shows zero.
> Your case owner is {p22}, she is back on Thursday.
> VMware Global Support
""", "p19 p9 l9 l17 t6 l19 p22",
     ["Support case", "Hersteller", "Hosttausch", "Cluster", "maintenance mode", "Resyncing Objects", "disk group",
      "VMware Global Support"])

case("mail-en-disclaimer", "mail", "en",
     "English mail, signature with registered office and disclaimer", "pricing-request.txt", """
From: "{r22}" <{u22}@{d11}>
Sent: 14 December 2026 11:26
To: presales
Subject: Pricing request, 40 Windows Server VMs and 6 SQL Server instances

Hello,

Following the workshop with {p6} last week, could you price the attached inventory for a three year term?
Please quote reserved and pay-per-use separately. The SQL Server Enterprise licences are ours (bring your
own licence), the Windows Server Datacenter licences are not.

Many thanks
{f22}

{p22}
IT Procurement Manager
{co11}
Registered office: 9 {st7}, {t10}. Registered in England and Wales, company number 99887766.
This email and any attachment are confidential. If you are not the intended recipient please delete it.
""", "r22 u22 d11 p6 p22 co11 st7 t10",
     ["Pricing request", "Windows Server", "SQL Server Enterprise", "bring your", "IT Procurement Manager",
      "Registered office", "England and Wales", "confidential"])

case("mail-de-am-schrieb", "mail", "de", "German reply, quoted with Am ... schrieb", "antwort-netzplan.txt", """
Hallo {f7},

passt, dann nehmen wir für das Transfernetz 172.29.8.0/29 und VLAN 3120. Die BGP-Session baue ich
am Donnerstag auf, AS 65010 auf eurer Seite ist notiert.

Den Lageplan vom Serverraum hat mir {f34} schon geschickt, danke dafür.

Grüße
{f10}

Am 09.12.2026 um 14:22 schrieb {p7} <{u7}@{d8}>:
> Hallo {f10},
> anbei der Netzplan für den Standort {t7}. Das Transfernetz zum Cloud-Gateway fehlt noch,
> bitte schlag eins vor. Ansprechpartner vor Ort für den Rackzugang ist {p34} (Haustechnik).
> Viele Grüße
> {p7}
> {co8}, IT-Betrieb
""", "f7 f10 f34 p7 u7 d8 t7 p34 l34 co8",
     ["Transfernetz", "BGP-Session", "Lageplan", "Serverraum", "Netzplan", "Cloud-Gateway", "Rackzugang",
      "Haustechnik"])

case("mail-ru-to-german-vendor", "mail", "ru",
     "Russian mail naming German colleagues in Latin letters", "zapros-kp.txt", """
Тема: Запрос коммерческого предложения на аренду серверов

Добрый день, коллеги!

Компания {rco3} готовит перенос системы 1С и файлового архива из собственной серверной в облако.
Наш немецкий партнёр, {co12}, рекомендовал обратиться к вам. Контактное лицо с их стороны -
{p17}, почта {u17}@{d12}.

Просим прислать расчёт на 12 виртуальных машин (в сумме 96 vCPU, 512 ГБ памяти, 8 ТБ на SSD)
и отдельно стоимость резервного копирования. Технические вопросы можно задать нашему администратору:
{c5}, тел. +7 (555) 010-45-67.

Заранее благодарю,
{cf4} {cl4}
менеджер по закупкам
""", "rco3 rb3 co12 p17 u17 d12 c5 cl4",
     ["коммерческого предложения", "серверной", "облако", "виртуальных машин", "vCPU", "SSD",
      "резервного копирования", "менеджер по закупкам"])

case("mail-en-eml-headers", "mail", "en", "raw message with Received lines and host names", "raw-message.eml", """
Return-Path: <{u31}@{d7}>
Received: from mx2.{d7} (mx2.{d7} [198.51.100.24])
        by mail-gw01.{d2} with ESMTPS id 4Fq9xK2mZ8 (TLS1.3)
        for <{u4}@{d2}>; Fri, 11 Dec 2026 07:58:03 +0100 (CET)
Message-ID: <20261211065801.88142@exch-{bl7}-02.corp.{d7}>
From: "{l31}, {f31} (IT Ops)" <{u31}@{d7}>
To: {p4} <{u4}@{d2}>
Subject: Kubernetes node pool sizing
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"

Hi {f4},

we run 14 worker nodes today (16 vCPU, 64 GB each) on OpenShift 4.14. For the target platform I would
start with three node pools and the cluster autoscaler. Persistent volumes are about 2.1 TB on Ceph.

{f31}
""", "u31 d7 d2 u4 bl7 l31 p4",
     ["Return-Path", "Received", "ESMTPS", "Message-ID", "Kubernetes", "OpenShift", "cluster autoscaler", "Ceph"])

case("mail-de-mobile-short", "mail", "de", "short German mail from a phone, first names only", "kurze-antwort.txt", """
Betreff: Re: Re: Re: Zugang Jumphost

Moin {f17},

Zugang geht jetzt, danke. Der Jumphost hängt aber noch im alten VLAN, das muss {f35} morgen umstecken.
Ich bin ab 10 Uhr im Rechenzentrum {t8}, Halle 2, Käfig 14. Wenn was ist, ruf mich mobil an.

Passwort für den Tresor kommt per SMS, nicht per Mail.

VG {f38}

Von meinem iPhone gesendet

> Am 16.12.2026 um 19:04 schrieb {p17}:
> Probier es bitte nochmal, ich habe den Schlüssel neu hinterlegt und die Gruppe Admins-Linux ergänzt.
> Falls es wieder nicht geht, erreichst du {f35} bis 20 Uhr im Büro.
""", "f17 f35 t8 f38 p17",
     ["Zugang", "Jumphost", "Rechenzentrum", "Halle 2", "Käfig 14", "Passwort", "Tresor", "Admins-Linux"])

case("mail-en-invitation", "mail", "en",
     "meeting invitation with required and optional attendees", "invitation.txt", """
Subject: Cutover rehearsal, wave 2 (ERP and file services)
When: Tuesday, 12 January 2027 13:00-15:30 (UTC+01:00)
Where: Microsoft Teams Meeting; room Rotterdam for those on site in {t2}

Organizer: {p43}
Required: {p12}; {p28}; {p33}
Optional: {p2}

Agenda
1. Go / no-go criteria (owner: {i43})
2. Rollback plan for the file cluster, 20 min
3. DNS switch and TTL, {f28} to present
4. Hypercare rota, weekend cover

Please read the runbook v0.9 before the meeting. Mr {l33} needs remote access by Monday, the request is
with the Service Desk.
________________________________________
Join on your computer or mobile app. Meeting ID: 555 010 221 9
""", "p43 p12 p28 p33 p2 i43 l33 t2",
     ["Cutover rehearsal", "Microsoft Teams Meeting", "Organizer", "Required", "Optional", "Agenda", "Rollback plan",
      "Hypercare"])

case("mail-ru-declined", "mail", "ru",
     "Russian mail, surnames in genitive, dative and instrumental", "soglasovanie-okna.txt", """
Тема: RE: согласование окна работ на 19 декабря

{cf3}, привет.

С {ci1} поговорила, он не против. От {cg4} пока ответа нет, она в отпуске до среды. Без её подписи
отключать основную СХД нельзя, поэтому предлагаю так: кластер баз данных переключаем в субботу,
а хранилище - через неделю.

Передай, пожалуйста, {cd5}, чтобы подготовил снимки виртуальных машин заранее. И напомни {rsg}
про сертификат для балансировщика, старый истекает 31.12.

Кстати, договор с {rco2} продлили, счёт придёт в январе.

{cs6}
""", "ci1 cl1 cg4 cd5 cl5 rsg rs rco2 rb2",
     ["согласование", "отпуске", "СХД", "кластер баз данных", "хранилище", "снимки виртуальных машин", "сертификат",
      "балансировщика"])

case("mail-de-provider-order", "mail", "de",
     "order confirmation of an invented carrier", "auftragsbestaetigung-leitung.txt", """
Betreff: Auftragsbestätigung 88-204417, Ethernet Connect 1 Gbit/s

Sehr geehrte Frau {l20},

wir bestätigen Ihren Auftrag vom 02.12.2026:

Produkt:            Ethernet Connect 1 Gbit/s, Laufzeit 36 Monate
A-Ende:             {co10}, {st3} 3, 48997 {t6}, Gebäude C, Raum 0.14
B-Ende:             Rechenzentrum {t1}, Meet-Me-Room 2, Übergabe an Cross Connect
Bereitstellung:     voraussichtlich KW 6/2027
Technischer Kontakt: {p20}, Tel. +49 555 0100-640

Der Hausanschluss erfordert eine Begehung. Unser Techniker meldet sich bei Ihnen zur Terminabsprache.

Freundliche Grüße
{p16}
Auftragsmanagement Geschäftskunden
{co15}
""", "l20 co10 b10 st3 t6 t1 p20 p16 co15 b15",
     ["Auftragsbestätigung", "Ethernet Connect", "Laufzeit", "A-Ende", "Meet-Me-Room", "Cross Connect",
      "Hausanschluss", "Begehung"])

case("mail-en-escalation", "mail", "en", "escalation mail naming people in running prose", "escalation-backup.txt", """
Subject: ESCALATION: backup jobs failing since Sunday, third night in a row

All,

I am escalating this because we are now outside our recovery point objective for the finance systems.

Timeline: Sunday 01:10 the first Commvault job failed with a media agent timeout. Monday {l25} restarted
the media agent, no effect. Tuesday {p27} found that the storage firewall drops port 8403 since the
rule cleanup that {l31}'s team did on Friday.

What I need today:
- {l31} to roll back change CHG0048812
- {f27} to rerun the full backup of the SAP HANA tenant and report by 18:00
- a root cause report by Friday

{p21}
Head of Cloud Platform
""", "l25 p27 l31 p21",
     ["ESCALATION", "recovery point objective", "Commvault", "media agent", "storage firewall", "rule cleanup",
      "SAP HANA", "root cause report"])

case("mail-mixed-ru-en", "mail", "mixed", "Russian mail with an English quoted reply", "re-terraform-state.txt", """
Тема: Re: Terraform state в общем бакете

{cf5}, посмотри, пожалуйста, что ответили англичане. Я правильно понимаю, что блокировку state
они делают через отдельную таблицу, а не в самом бакете? Если да, {cfd3} надо переделать пайплайн.

{cs6}

> From: {p24}
> Sent: Tuesday, December 15, 2026 4:12 PM
> Subject: Terraform state in the shared bucket
>
> Hi {cs6},
> yes, we keep one state file per environment in the shared bucket and lock it with a separate table.
> {l23} wrote the module, the repository is on our GitLab under platform/terraform-backend.
> Cheers, {f24}
""", "p24 l23",
     ["Terraform state", "бакете", "блокировку", "пайплайн", "shared bucket", "environment", "GitLab",
      "terraform-backend"])

case("mail-de-control-wartung", "mail", "de",
     "control: maintenance announcement without any name", "wartungsankuendigung.txt", """
Betreff: Ankündigung Wartungsarbeiten am Storage-Cluster, Samstag 22:00 bis Sonntag 04:00 Uhr

Sehr geehrte Damen und Herren,

im genannten Zeitraum aktualisieren wir die Firmware der Speichersysteme im Rechenzentrum. Betroffen sind
alle Volumes der Klasse Premium und Standard. Die Arbeiten erfolgen im laufenden Betrieb, es kann jedoch
zu kurzen Verzögerungen bei Schreibzugriffen kommen.

Was Sie tun müssen:
- Planen Sie in diesem Zeitfenster keine Datenbank-Reorganisation und keinen Vollexport.
- Prüfen Sie am Sonntag die Ergebnisse Ihrer Sicherungsaufträge.

Was sich nicht ändert: IP-Adressen, Freigaben, Berechtigungen und Snapshots bleiben erhalten.

Bei Rückfragen wenden Sie sich bitte an den Service Desk unter der bekannten Rufnummer.

Mit freundlichen Grüßen
Ihr Betriebsteam Speicher und Sicherung
""", "",
     ["Ankündigung", "Wartungsarbeiten", "Storage-Cluster", "Firmware", "Speichersysteme", "Premium", "Vollexport",
      "Sicherungsaufträge"])

case("mail-de-turkish-names", "mail", "de",
     "German mail, Turkish names with special letters", "abstimmung-ad-sync.txt", """
Von: {p28} <{u28}@{d6}>
An: {p29}; {p30}
Betreff: Abstimmung Entra Connect und Passwort-Hash-Sync

Hallo zusammen,

kurze Zusammenfassung von heute:
- Frau {l29} richtet den Staging-Server für Entra Connect ein (Windows Server 2022, 4 vCPU, 16 GB).
- Herr {l30} klärt mit dem Betriebsrat, ob Passwort-Hash-Sync zulässig ist. Sonst bleibt es bei ADFS.
- Die OU "Dienstkonten" wird vom Sync ausgeschlossen.

Den nächsten Termin stelle ich für Donnerstag ein.

Viele Grüße
{p28}
Systemadministrator Active Directory
{co6}, Werk {t4}
""", "p28 u28 d6 p29 p30 l29 l30 co6 t4",
     ["Entra Connect", "Passwort-Hash-Sync", "Staging-Server", "Betriebsrat", "ADFS", "Dienstkonten",
      "Systemadministrator Active Directory", "Zusammenfassung"])

# ---------------------------------------------------------------------------------------------------------------
# tickets
# ---------------------------------------------------------------------------------------------------------------

case("ticket-en-servicenow-incident", "ticket", "en",
     "ServiceNow incident export with work notes", "INC0091822.txt", """
Number:            INC0091822
Opened:            2026-12-07 06:48:11
Opened by:         {p24}
Caller:            {p22}
Assignment group:  Network Operations
Assigned to:       {p31}
Watch list:        {u21}@{d7}; {u23}@{d7}
Priority:          2 - High
Short description: Site-to-site VPN to the warehouse drops every 40 minutes
Configuration item: fw-{tl10}-edge-01

Work notes
2026-12-07 07:02 - {p31} (Work notes)
IKEv2 rekey fails, phase 2 lifetime mismatch (3600 vs 28800). Asked the caller for the peer config.
2026-12-07 08:15 - {p22} (Additional comments)
Peer is managed by {b15}, I have opened a case with them, reference 5-7741.
2026-12-07 11:40 - {p31} (Work notes)
Lifetime aligned on both ends, tunnel stable for 2 h. @{l24} please confirm and I will resolve.
""", "p24 p22 p31 u21 u23 d7 tl10 b15 l24",
     ["Opened by", "Caller", "Assignment group", "Network Operations", "Watch list", "Short description",
      "Work notes", "IKEv2"])

case("ticket-de-jira-export", "ticket", "de",
     "Jira issue export in German, comments with mentions", "CLOUD-412.txt", """
[CLOUD-412] Testmigration Fileserver, Berechtigungen fehlen nach Robocopy
Typ: Fehler    Status: In Arbeit    Priorität: Hoch
Autor: {p9}
Bearbeiter: {p10}
Beobachter: {p7}, {p8}
Komponente: Dateidienste
Erstellt: 09.12.2026 10:12    Aktualisiert: 10.12.2026 15:47

Beschreibung
Nach dem Testlauf fehlen auf dem Ziel die NTFS-Berechtigungen der Abteilungslaufwerke. Quelle ist
\\\\fs-{bl8}-01\\Abteilungen, Ziel der neue Cluster. Robocopy lief mit /MIR /COPY:DAT statt /COPYALL.

Kommentare
{p10} hat am 09.12.2026 13:30 kommentiert:
Bestätigt, /COPY:DAT kopiert keine ACL. Ich starte den Lauf heute Nacht mit /SEC /SECFIX neu.

{p7} hat am 10.12.2026 09:05 kommentiert:
@{p10} bitte den Ordner Personal auslassen, den darf nur Frau {l9} freigeben.

{p8} hat am 10.12.2026 15:47 kommentiert:
Lauf fertig, 1,2 Mio. Dateien, 3 Fehler wegen Pfadlänge. Protokoll hängt an.
""", "p9 p10 p7 p8 bl8 l9",
     ["Testmigration", "Berechtigungen", "Robocopy", "Bearbeiter", "Beobachter", "Dateidienste", "Beschreibung",
      "NTFS-Berechtigungen"])

case("ticket-ru-zayavka", "ticket", "ru",
     "Russian service desk request with an approval trail", "zayavka-48213.txt", """
Заявка № 48213
Тип: Запрос на обслуживание
Статус: На согласовании
Инициатор: {cn1}
Исполнитель: {cn5}
Наблюдатели: {cn2}; {cn4}
Создана: 11.12.2026 09:41

Описание:
Прошу выделить виртуальный сервер для стенда тестирования: 8 vCPU, 32 ГБ ОЗУ, диск 500 ГБ,
ОС Astra Linux 1.7, сеть - сегмент разработки. Срок - до 31.03.2027.

История:
11.12.2026 10:02 {cl5}: принято в работу, нужен код проекта для учёта затрат.
11.12.2026 10:30 {cl1}: код проекта П-2026-117, центр затрат 4410.
11.12.2026 14:15 {cl2}: согласовано со стороны ИБ при условии закрытого доступа из интернета.
12.12.2026 08:50 {cl5}: сервер создан, адрес 10.77.3.21, доступ выдан группе разработчиков.
""", "cn1 cn5 cn2 cn4 cl5 cl1 cl2",
     ["Заявка", "Запрос на обслуживание", "Инициатор", "Исполнитель", "Наблюдатели", "виртуальный сервер",
      "Astra Linux", "центр затрат"])

case("ticket-en-jira-json", "ticket", "en",
     "Jira issue as JSON, account names and display names", "issue-export.json", """
{{
  "key": "MIG-207",
  "fields": {{
    "summary": "Oracle RAC to managed PostgreSQL: assessment of PL/SQL packages",
    "issuetype": {{"name": "Task"}},
    "status": {{"name": "In Review"}},
    "reporter": {{"displayName": "{p21}", "name": "{s21}", "emailAddress": "{u21}@{d7}"}},
    "assignee": {{"displayName": "{p25}", "name": "{s25}", "emailAddress": "{u25}@{d7}"}},
    "labels": ["database", "wave-3", "ora2pg"],
    "components": [{{"name": "Data Platform"}}],
    "customfield_10410": "Cost centre 7120"
  }},
  "comments": [
    {{"author": "{s25}", "created": "2026-12-04T10:21:00.000+0100",
      "body": "ora2pg report: 412 packages, 37 with autonomous transactions. Needs a manual rewrite."}},
    {{"author": "{s21}", "created": "2026-12-04T13:02:00.000+0100",
      "body": "[~{s23}] can you estimate the rewrite? {f25} thinks about 25 person days."}}
  ]
}}
""", "p21 s21 u21 d7 p25 s25 u25 s23",
     ["summary", "Oracle RAC", "PostgreSQL", "PL/SQL", "reporter", "assignee", "displayName", "Data Platform"])

case("ticket-de-change-request", "ticket", "de", "German change request form with approvers", "CHG0031177.txt", """
Change Request CHG0031177
Titel:              Umstellung DNS-Forwarder auf neue Resolver
Kategorie:          Standard Change
Antragsteller:      {r19}
Change Manager:     {r16}
Durchführender:     {r36}
Genehmiger (CAB):   {r15}; {r20}
Geplanter Beginn:   17.12.2026 20:00
Geplantes Ende:     17.12.2026 21:30

Begründung
Die alten Resolver 10.1.1.53 und 10.1.1.54 werden abgeschaltet. Alle Domain Controller am Standort {t6}
erhalten die neuen Forwarder 10.8.0.10 und 10.8.0.11.

Risiko und Rückfallplan
Risiko gering. Rückfall: alte Forwarder wieder eintragen, Dauer 10 Minuten.

Abnahme
Test durch den Antragsteller mit nslookup und Resolve-DnsName. Freigabe im CAB am 15.12. erteilt,
Protokollführer Herr {l38}.
""", "r19 r16 r36 r15 r20 t6 l38",
     ["Change Request", "Standard Change", "Antragsteller", "Change Manager", "Durchführender", "Genehmiger",
      "Resolver", "Domain Controller"])

case("ticket-en-problem-record", "ticket", "en", "problem record with a people table in markdown", "PRB0004410.md", """
# PRB0004410: Intermittent packet loss on the storage VLAN

| Field | Value |
|---|---|
| Problem manager | {p23} |
| Raised by | {p12} |
| Vendor contact | {p2}, {co1} |
| Related incidents | INC0090771, INC0090790, INC0091003 |
| State | Root cause analysis |

## Summary
Since the switch firmware upgrade on 28 November the iSCSI paths flap on two of eight hosts.

## Notes
- 2026-12-01 {l23}: MTU on the new uplinks is 1500, storage VLAN expects 9000.
- 2026-12-02 {l12}: jumbo frames enabled on Po12 and Po13, errors gone on host 3, host 6 still flaps.
- 2026-12-03 {f2} ({b1} support): bad transceiver in port Eth1/27, RMA raised.

## Next
Replace the transceiver, monitor for 7 days, then close.
""", "p23 p12 p2 co1 l23 l12 b1",
     ["Problem manager", "Raised by", "Vendor contact", "Related incidents", "Root cause analysis", "iSCSI",
      "jumbo frames", "transceiver"])

case("ticket-ru-incident-comments", "ticket", "ru",
     "Russian incident, comments with short names", "incident-7731.txt", """
Инцидент INC-7731: недоступен портал самообслуживания
Приоритет: критический
Автор: {c6}
Назначен: {c3}
Группа: Администраторы платформы

Комментарии

[14:02] {c3}: Вижу 502 от балансировщика, бэкенды живы. Похоже на истёкший сертификат.
[14:05] {c6}: Сертификат выпускал {cl1} в прошлом году, он сейчас на больничном.
[14:09] {c3}: Тогда прошу {cs2} перевыпустить через наш удостоверяющий центр, CSR приложил.
[14:31] {c2}: Готово, новый сертификат и цепочка во вложении. Срок - до 14.12.2027.
[14:40] {c3}: Установил, портал отвечает 200. Причину и напоминание о сроке внесу в базу знаний.
[14:44] {c6}: Спасибо, закрываю. {cs3}, добавь ещё проверку срока в мониторинг.
""", "c6 c3 cl1 c2",
     ["Инцидент", "портал самообслуживания", "Приоритет", "Администраторы платформы", "балансировщика",
      "Сертификат", "удостоверяющий центр", "базу знаний"])

case("ticket-de-anforderung-benutzer", "ticket", "de",
     "German user request, account names built from names", "RITM0077120.txt", """
Anforderung RITM0077120: Neuanlage Benutzerkonto und Postfach
Angefordert für:  {p39}
Angefordert von:  {p37} (Vorgesetzte)
Eintrittsdatum:   01.01.2027
Abteilung:        Controlling, Kostenstelle 3310
Standort:         {t7}

Aufgaben
SCTASK0102201  AD-Konto anlegen                 erledigt   Anmeldename {s39}, UPN {u39}@{d9}
SCTASK0102202  Postfach und Lizenz M365 E3      erledigt   Alias {u39}
SCTASK0102203  Gruppen wie Referenzbenutzer     offen      Referenz: {s35}
SCTASK0102204  Notebook und Dockingstation      offen      Ausgabe durch den Vor-Ort-Service

Hinweis des Bearbeiters
Das Konto ist bis zum Eintrittsdatum deaktiviert. Das Startkennwort geht per Brief an die Vorgesetzte.
""", "p39 p37 t7 s39 u39 d9 s35",
     ["Anforderung", "Neuanlage", "Benutzerkonto", "Postfach", "Vorgesetzte", "Eintrittsdatum", "Controlling",
      "Anmeldename"])

case("ticket-en-vendor-case", "ticket", "en",
     "vendor support case history, customer and partner names", "case-history.txt", """
Case 03381207 - Severity 2 - Product: NetApp ONTAP 9.13
Account: {co7}
Partner: {co3}
Contact: {p21} ({u21}@{d7})
Case owner: Technical Support, Storage EMEA

12/08 09:14 Customer: SnapMirror relationships to the DR cluster report "lagging" since the WAN change.
12/08 10:40 Support: Please upload an AutoSupport from both clusters and the output of "snapmirror show -fields lag-time".
12/08 13:05 Partner ({p6}, {b3}): AutoSupport uploaded. Throttle was set to 20 MB/s during the WAN change
            and never removed.
12/08 13:50 Support: Confirmed. Set the throttle to unlimited and watch the lag for 24 h.
12/09 14:02 Customer: Lag is below 15 minutes on all volumes. {l21} agrees to close.
""", "co7 b7 co3 b3 p21 u21 d7 p6 l21",
     ["Severity 2", "NetApp ONTAP", "Account", "Partner", "Case owner", "Technical Support", "SnapMirror",
      "AutoSupport"])

case("ticket-de-stoerung-freitext", "ticket", "de",
     "German incident, free text of a caller with names in prose", "stoerung-drucker-sap.txt", """
Störungsmeldung 2026-118834
Kategorie: SAP / Druck
Meldender: Lagerleitung Halle 3
Erfasst durch: 1st Level

Freitext des Anrufers:
"Seit heute früh kommen die Lieferscheine nicht mehr aus dem Drucker an Rampe 4. Der Kollege {l34} hat
schon neu gestartet, hat nichts gebracht. Frau {l44} aus der Disposition sagt, im SAP steht der
Spoolauftrag auf Fehler. Bitte dringend, die LKW stehen. Rückruf an {f34}, Durchwahl 288."

Analyse 2nd Level:
Ausgabegerät LP04 zeigt auf den alten Printserver, der am Wochenende abgeschaltet wurde. Gerät in SPAD
auf den neuen Server umgestellt, Spoolaufträge neu angestoßen. Rückmeldung von Herrn {l34}: druckt wieder.
""", "l34 l44",
     ["Störungsmeldung", "Meldender", "Lagerleitung", "Freitext", "Lieferscheine", "Drucker", "Disposition",
      "Spoolauftrag"])

case("ticket-en-access-request", "ticket", "en",
     "access request with approver chain and group names", "REQ-55871.txt", """
Request REQ-55871
Item: Privileged access, production subscription
Requested for: {p33} (external, {co2})
Requested by: {p43}
Line manager approval: approved by {p21} on 2026-12-10
Security approval: approved by {p24} on 2026-12-11
Valid from 2026-12-14 to 2027-03-31

Roles
- Contributor on resource group rg-prod-erp-weu
- Reader on the hub network subscription
- Member of the group SEC-PIM-Platform-Admins (eligible, 8 h activation)

Conditions
MFA with a hardware token, access only from the jump host, session recording on.
Account name: ext-{s33}. The account is disabled automatically on the end date.

Comment from {l24}: please add {f33} to the weekly access review list.
""", "p33 co2 b2 p43 p21 p24 s33 l24",
     ["Privileged access", "production subscription", "Requested for", "Line manager approval", "Contributor",
      "resource group", "hardware token", "jump host"])

case("ticket-ru-change", "ticket", "ru",
     "Russian change record, responsible persons in a list", "izmenenie-2291.txt", """
Запрос на изменение RFC-2291
Название: Обновление прошивки коммутаторов ядра сети
Площадка: {rt2}, серверная № 2
Окно работ: 20.12.2026 с 01:00 до 05:00

Ответственные:
- руководитель изменения: {cf1} {cp1} {cl1}
- исполнитель: {cn3}
- контроль со стороны заказчика: {cl6} {cf6} {cp6}
- подрядчик: {rco3}, инженер {cx}

План:
1. Резервная копия конфигурации обоих коммутаторов.
2. Обновление резервного узла, проверка стека и протокола OSPF.
3. Переключение, обновление основного узла.
4. Проверка: доступность шлюзов, кластер виртуализации, телефония.

План отката: загрузка предыдущего образа, 20 минут на узел.
Результат: выполнено без замечаний, акт подписали {cxl} и {cl3}.
""", "rt2 cl1 cn3 cl6 rco3 cx cxl",
     ["Запрос на изменение", "прошивки коммутаторов", "серверная", "Ответственные", "исполнитель", "подрядчик",
      "OSPF", "План отката"])

case("ticket-en-control-incident", "ticket", "en", "control: incident with roles and groups only", "INC0093310.txt", """
Number:            INC0093310
Opened by:         Monitoring Integration
Caller:            Service Account
Assignment group:  Database Operations
Assigned to:       On-Call Engineer
Priority:          3 - Moderate
Short description: Tablespace USERS above 90 percent on the Reporting database

Work notes
06:12 Event Management: threshold breached, alert forwarded by the Monitoring Integration.
06:20 On-Call Engineer: added a 32 GB datafile, autoextend on. Usage back to 71 percent.
06:25 On-Call Engineer: the nightly Data Warehouse load doubled since the Finance release.
07:40 Problem Management: linked to the capacity review of the Storage Team, due in January.
08:05 Service Desk: caller informed, incident resolved, closure code Solved (Permanently).

Related: Change Advisory Board agenda, Capacity Plan, Runbook Oracle Tablespaces.
""", "",
     ["Monitoring Integration", "Service Account", "Database Operations", "On-Call Engineer", "Tablespace",
      "Event Management", "Data Warehouse", "Storage Team"])

case("ticket-de-major-incident", "ticket", "de",
     "German major incident report with a timeline", "major-incident-bericht.md", """
# Major Incident MI-2026-031: Ausfall Citrix-Farm

**Incident Manager:** {p18}
**Technische Leitung:** {p17}
**Kommunikation an Fachbereiche:** {p16}

## Zeitleiste
- 07:42 Erste Meldungen aus dem Werk {t5}, Anmeldung an Citrix nicht möglich.
- 07:55 {l17} stellt fest: Lizenzserver nicht erreichbar, VM nach Storage-vMotion ohne Netz.
- 08:10 {l18} ruft den Major Incident aus und informiert die Geschäftsführung.
- 08:25 Portgruppe korrigiert, Lizenzserver wieder online, Anmeldungen laufen.
- 09:00 Entwarnung durch Frau {l16} per Rundmail.

## Ursache
Bei der Storage-vMotion am Vorabend wurde die VM auf eine Portgruppe ohne VLAN 214 gelegt.

## Maßnahmen
1. Vier-Augen-Prinzip für Änderungen an Infrastruktur-VMs ({l17}, bis 15.01.).
2. Überwachung des Lizenzservers in Checkmk aufnehmen.
""", "p18 p17 p16 t5 l17 l18 l16",
     ["Major Incident", "Citrix-Farm", "Incident Manager", "Technische Leitung", "Zeitleiste", "Lizenzserver",
      "Geschäftsführung", "Portgruppe"])

case("ticket-mixed-handover", "ticket", "mixed",
     "shift handover note, German and English mixed", "schichtuebergabe.txt", """
Schichtübergabe NOC, Nachtschicht -> Frühschicht, 12.12.2026

Offen:
1) INC0092001 Backup Exchange DAG failed twice. {f10} hat das Ticket, wartet auf Rückruf vom Hersteller.
2) CHG0031201 Patchday Linux: 41 von 44 Hosts done, die drei Oracle-Hosts macht {l3} am Montag selbst.
3) Kunde {b8} meldet langsame VPN-Einwahl seit 05:30, noch kein Ticket, bitte beobachten.

Erledigt:
- Zertifikat auf dem Reverse Proxy getauscht (lief heute ab).
- Rufbereitschaft getauscht: statt {p5} hat am Wochenende {p4} das Bereitschaftshandy.

Hinweise:
Zutritt Rechenzentrum {t1} am Samstag nur mit Voranmeldung. Schlüssel liegt beim Pförtner.

Übergeben von: {i10}    Übernommen von: {i5}
""", "l3 b8 p5 p4 t1 i10 i5",
     ["Schichtübergabe", "Nachtschicht", "Frühschicht", "Exchange DAG", "Patchday", "Reverse Proxy",
      "Rufbereitschaft", "Bereitschaftshandy"])

# ---------------------------------------------------------------------------------------------------------------
# chat exports
# ---------------------------------------------------------------------------------------------------------------

case("chat-de-teams-export", "chat", "de",
     "Teams channel export, bracket time and full names", "teams-kanal-migration.txt", """
[09:14] {p17}: Guten Morgen, der Sync vom Fileserver ist über Nacht durchgelaufen, 2,3 TB.
[09:15] {p18}: Super. Gab es Fehler?
[09:17] {p17}: 14 Dateien mit zu langem Pfad, alle im Laufwerk Konstruktion. Liste liegt im Kanal.
[09:21] {p15}: Die kann {f20} umbenennen, das sind ihre Projekte.
[09:22] {p20}: Mach ich bis Mittag.
[09:30] {p18}: @{p15} wann schalten wir DFS um?
[09:34] {p15}: Freitag 18 Uhr, wenn der Betriebsrat nichts dagegen hat. Ich frage Herrn {l19}.
[09:41] {p17}: Dann plane ich den letzten Delta-Sync für Freitag 17 Uhr ein.
[09:42] {p20}: 👍
""", "p17 p18 p15 p20 l19",
     ["Guten Morgen", "Sync", "Fileserver", "Laufwerk Konstruktion", "Kanal", "DFS", "Betriebsrat", "Delta-Sync"])

case("chat-en-slack-export", "chat", "en",
     "Slack export, display name and time on a line of their own", "slack-platform-team.txt", """
#platform-team

{p23}  10:02 AM
has anyone touched the ingress controller in staging? getting 503s since the helm upgrade

{p24}  10:03 AM
that was me, sorry. chart 4.9 changed the default for proxy-body-size

{p23}  10:05 AM
ok. can you pin it and tell <@{s21}>? he is demoing to the customer at 11

{p24}  10:06 AM
on it. {f21} already pinged me

{p21}  10:11 AM
thanks both. also: who owns the Grafana dashboards for the node pools? {l25} left and they point to his
personal folder

{p23}  10:12 AM
I'll move them to the Platform folder this afternoon
""", "p23 p24 s21 p21 l25",
     ["ingress controller", "staging", "helm upgrade", "proxy-body-size", "customer", "Grafana", "node pools",
      "Platform folder"])

case("chat-ru-patronymics", "chat", "ru",
     "Russian messenger chat with patronymics and short forms", "chat-ekspluatatsiya.txt", """
[10:02] {cf1} {cp1}: Коллеги, доброе утро. Что по переезду базы 1С?
[10:03] {cs3}: Доброе. Выгрузку сделал ночью, 340 ГБ. Заливаю на новый сервер.
[10:03] {cf1} {cp1}: Хорошо. {cf2} {cp2}, лицензии перенесли?
[10:05] {cf2}: Да, вчера. Аппаратный ключ проброшен в виртуалку, сервер лицензий его видит.
[10:06] {cs3}: {cs1}, а можно мне ещё 16 гигов памяти на этот сервер? SQL всё съел.
[10:07] {cf1} {cp1}: Можно. Оформи заявку, я согласую.
[10:11] {cs5}: Я могу добавить прямо сейчас, перезагрузка не нужна.
[10:12] {cf1} {cp1}: {cs5}, добавляй. {cs4} пусть проверит резервное копирование после этого.
[10:15] {cs4}: Проверю после обеда.
""", "cs3 cs1 cs5 cs4 cfp1 cfp2",
     ["Коллеги", "переезду базы", "Выгрузку", "лицензии", "Аппаратный ключ", "сервер лицензий", "заявку",
      "резервное копирование"])

case("chat-de-whatsapp-export", "chat", "de",
     "WhatsApp export of an on-call group, German", "bereitschaft-chat.txt", """
12.12.26, 22:41 - {p36}: Jemand wach? USV in Raum 1.07 piept
12.12.26, 22:43 - {p38}: Bin dran. Welche, die APC oder die Eaton?
12.12.26, 22:44 - {p36}: Die Eaton am Rack 3. Display sagt Batterie tauschen
12.12.26, 22:47 - {p38}: Ok das ist nur die Warnung. Läuft die Klima?
12.12.26, 22:48 - {p36}: Ja 21 Grad
12.12.26, 22:52 - {p38}: Dann reicht Montag. Ich bestell die Batterien, {f35} hat die Teilenummer
12.12.26, 22:53 - {p35}: 5E-1500-BAT, liegt im Wiki unter Haustechnik
12.12.26, 22:55 - {p36}: Danke euch. Den Alarm quittier ich, sonst ruft der Wachdienst wieder {l37} an
12.12.26, 22:56 - {p38}: 😂 gute Nacht
""", "p36 p38 p35 l37",
     ["USV", "APC", "Eaton", "Rack 3", "Batterie", "Klima", "Teilenummer", "Wiki"])

case("chat-en-teams-first-names", "chat", "en", "Teams chat, first names only in the talk", "chat-export-dba.txt", """
{f22} {l22}, 14:02
Quick one: is the Always On listener moving with wave 2 or wave 3?

{f27} {l27}, 14:04
Wave 3. {f33} wants the application servers over first.

{f22} {l22}, 14:05
Fine by me, but then the linked server to the reporting instance crosses the VPN for two weeks.
{f33}, are you ok with that latency?

{f33} {l33}, 14:09
Measured 18 ms yesterday. The nightly ETL will be slower, the dashboards do not care.
Ask {f23} whether the ETL window can start at 22:00 and not at midnight.

{f27} {l27}, 14:10
He is off until Thursday. I will put it on the agenda for the stand-up.
""", "p22 p27 p33",
     ["Always On listener", "wave 3", "application servers", "linked server", "reporting instance", "latency",
      "nightly ETL", "dashboards"])

case("chat-ru-telegram-export", "chat", "ru",
     "Russian group chat export, nick style headers", "gruppa-dezhurnye.txt", """
{c5}, [13.12.2026 21:14]
Упал канал до филиала в {rt2}. Основной провайдер молчит, резерв поднялся.

{c3}, [13.12.2026 21:16]
Вижу. BGP-сессия с {rb1} лежит с 21:09. Заявку им открыл?

{c5}, [13.12.2026 21:17]
Да, номер 771204. Дежурный сказал - авария на магистрали, срок 4 часа.

{c4}, [13.12.2026 21:20]
Ребята, на резерве всего 50 мегабит. Отключите репликацию СХД до утра, иначе телефония захлебнётся.

{c3}, [13.12.2026 21:22]
Отключил. {cs5}, напиши {cd1}, он просил сообщать о таких авариях сразу.

{c5}, [13.12.2026 21:23]
Написал. И {cg6} поставил в копию.
""", "c5 rt2 c3 rb1 c4 cd1 cg6",
     ["канал до филиала", "провайдер", "резерв", "BGP-сессия", "Дежурный", "авария на магистрали",
      "репликацию СХД", "телефония"])

case("chat-de-first-names-only", "chat", "de",
     "German chat, only first names, lower case writing", "chat-admins.txt", """
[08:01] {f34}: moin
[08:01] {f39}: moin moin
[08:03] {f34}: hat einer von euch gestern den patch auf dem wsus freigegeben?
[08:04] {f39}: nee, das war bestimmt {f36}
[08:06] {f36}: schuldig. kb5048667, nur für die testgruppe
[08:07] {f34}: dann ist die testgruppe falsch, bei mir hängen 30 clients aus der buchhaltung drin
[08:09] {f36}: ups. schau ich mir an. {f39} kannst du solange die genehmigung zurückziehen?
[08:10] {f39}: mach ich
[08:15] {f36}: gefunden, die gpo zeigt auf die falsche ou. gefixt
[08:16] {f34}: danke. sag bitte noch frau {a37} bescheid, die hat schon zweimal angerufen
[08:17] {f36}: 👍
""", "f34 f39 f36 a37",
     ["moin", "patch", "wsus", "testgruppe", "clients", "buchhaltung", "genehmigung", "gpo"])

case("chat-en-mentions-handles", "chat", "en", "chat with at-handles built from names", "war-room-chat.log", """
2026-12-09 18:02:11 <{u24}> war room open for the DNS cutover, bridge is up
2026-12-09 18:02:40 <{u31}> @{u24} ack. TTL was lowered to 300 on Monday, all zones
2026-12-09 18:04:02 <{u23}> zone transfer to the new resolvers ok, serial 2026120904
2026-12-09 18:06:19 <{u24}> go for the NS change? @{u21} you have the registrar login
2026-12-09 18:06:55 <{u21}> changing now... done for {d7}
2026-12-09 18:11:30 <{u31}> seeing answers from the new servers from 3 of 4 probes
2026-12-09 18:19:47 <{u23}> mail flow ok, SPF and DKIM lookups resolve
2026-12-09 18:25:03 <{u24}> thanks all. @{u31} please keep the old servers up until Friday
2026-12-09 18:25:20 <{u31}> will do
""", "u24 u31 u23 u21 d7",
     ["war room", "DNS cutover", "bridge", "zone transfer", "resolvers", "registrar", "probes", "SPF and DKIM"])

case("chat-mixed-de-en-standup", "chat", "mixed",
     "stand-up notes from a chat bot, German and English", "standup-bot.txt", """
Daily Stand-up, Team Cloud Migration, 14.12.2026 (posted by Standup Bot)

{p8}
  Yesterday: Terraform-Module für das Hub-Netz fertig, PR ist offen
  Today: Review mit {f1}, danach Peering zum Shared-Services-VNet
  Blockers: keine

{p1}
  Yesterday: Azure Migrate Appliance am Standort {t2} installiert
  Today: Discovery der 60 VMs starten
  Blockers: Firewall-Freischaltung fehlt noch, liegt bei {l3}

{p3}
  Yesterday: krank
  Today: Freischaltung für {f1}, dann Change für den ExpressRoute-Test
  Blockers: brauche die ASN vom Provider ({b13})

Not reported: {p9}
""", "p8 p1 t2 l3 p3 b13 p9",
     ["Daily Stand-up", "Standup Bot", "Yesterday", "Blockers", "Terraform-Module", "Hub-Netz", "Peering",
      "Azure Migrate Appliance"])

case("chat-ru-short-forms", "chat", "ru", "Russian chat, short forms and a surname as address", "chat-seteviki.txt", """
{cs1} 11:20
{cs3}, ты vlan 315 на ядре прописал?

{cs3} 11:21
прописал, но транк до стойки 7 не трогал. там {cl5} вчера что-то менял

{cs5} 11:23
я только описание портов поправил, транки не трогал, честное слово

{cs1} 11:24
{cl5}, без обид, просто проверь allowed vlan на Te1/0/14

{cs5} 11:27
ну да, 315 там нет. добавил. извиняюсь

{cs6} 11:28
мальчики, у меня из-за вас тестовый стенд полчаса без сети. с вас кофе

{cs3} 11:29
{cs6}, с {cg5} кофе, не с меня :)
""", "cs1 cs3 cl5 cs5 cs6 cg5",
     ["vlan 315", "ядре", "транк", "стойки 7", "описание портов", "allowed vlan", "тестовый стенд", "кофе"])

case("chat-en-control-bot-alerts", "chat", "en",
     "control: alert channel with bots and team names only", "alerts-channel.txt", """
#alerts-production

Alertmanager  02:14
[FIRING:1] KubePodCrashLooping (namespace payments, pod ledger-api-7c9d, container app)

Grafana OnCall  02:14
Escalation Chain "Platform Primary" started. Notifying the On-Call Engineer of the Payments Team.

Deploy Bot  02:19
Rollback of release 2026.12.3 to 2026.12.2 requested from the Incident Channel.

Argo CD  02:21
Application ledger-api synced to revision 8f3a1c2. Health: Progressing.

Argo CD  02:23
Application ledger-api Health: Healthy.

Alertmanager  02:25
[RESOLVED] KubePodCrashLooping (namespace payments)

Grafana OnCall  02:25
Alert group resolved. Post Incident Review scheduled by the Reliability Guild for Tuesday.
""", "",
     ["Alertmanager", "KubePodCrashLooping", "Grafana OnCall", "Escalation Chain", "On-Call Engineer",
      "Payments Team", "Deploy Bot", "Argo CD"])

case("chat-de-kunde-dienstleister", "chat", "de",
     "German chat between customer and service provider", "projektchat.txt", """
{l15}, {f15} ({b6}) 13:05
Hallo Herr {l10}, haben Sie die Zugangsdaten für den Bastion-Host bekommen?

{l10}, {f10} ({b5}) 13:07
Hallo Herr {l15}, ja, vielen Dank. Der Login klappt, aber sudo will ein Passwort, das ich nicht habe.

{l15}, {f15} ({b6}) 13:09
Das war Absicht, tut mir leid. Frau {l18} trägt Sie gleich in die Gruppe wheel ein.

{l18}, {f18} ({b6}) 13:14
Erledigt. Bitte einmal ab- und wieder anmelden.

{l10}, {f10} ({b5}) 13:16
Geht. Ich starte jetzt die Bestandsaufnahme mit dem RVTools-Export und melde mich gegen 16 Uhr.

{l15}, {f15} ({b6}) 13:17
Prima. Bei Fragen zum vCenter bitte direkt an Herrn {l17}.
""", "l15 b6 l10 b5 l18 l17",
     ["Zugangsdaten", "Bastion-Host", "Login", "sudo", "Passwort", "Gruppe wheel", "Bestandsaufnahme",
      "RVTools-Export"])

case("chat-en-irc-style", "chat", "en", "IRC style log, nick names are flast logins", "ops-channel.log", """
[16:40:12] * {s23} has joined #ops
[16:40:31] <{s23}> anyone know why prod-db-02 is in maintenance in Zabbix?
[16:41:02] <{s22}> {s27} set it, kernel patch
[16:41:50] <{s27}> yes. reboot at 17:00, replication is paused, failover tested on db-01
[16:42:15] <{s23}> ok. the change is not in the calendar though
[16:42:44] <{s27}> CHG0048901, approved by {l21} this morning. calendar sync is broken again
[16:43:10] <{s22}> I'll poke the ServiceNow admins
[17:06:33] <{s27}> prod-db-02 back, kernel 5.14.0-427, replication lag 0
[17:06:58] <{s23}> thx
[17:07:10] * {s27} has quit (Quit: dinner)
""", "s23 s22 s27 l21",
     ["has joined", "maintenance", "Zabbix", "kernel patch", "replication", "failover", "calendar sync",
      "ServiceNow admins"])

case("chat-ru-latin-names", "chat", "ru",
     "Russian chat about German colleagues, names in Cyrillic and Latin", "chat-proekt-de.txt", """
[15:31] {cs2}: Немцы ответили по поводу сетевой схемы?
[15:32] {cs4}: Да, {scf1} {scl1} прислал файл. Но там нет адресов для DMZ.
[15:33] {cs2}: Спроси у {scl2}, он у них главный по сети.
[15:35] {cs4}: Он в отпуске. Вместо него {sc3}, но она только по серверам.
[15:36] {cs2}: Тогда пиши {scf4}, фамилию не помню, на В.
[15:37] {cs4}: {scl4}. Ок, напишу. В копию поставить {l5}?
[15:38] {cs2}: Поставь. И пусть пришлют выгрузку из vCenter, а не скриншоты.
[15:40] {cs4}: Написала на {u6}@{d8}, жду.
""", "scl1 scl2 sc3 scl4 l5 u6 d8",
     ["Немцы", "сетевой схемы", "файл", "DMZ", "главный по сети", "отпуске", "выгрузку из vCenter", "скриншоты"])

case("chat-de-sms-gateway", "chat", "de", "German messages of an alerting gateway and replies", "alarm-sms.txt", """
Alarmierung Rufbereitschaft, Protokoll vom 13.12.2026

03:12 Gateway -> +49 555 0100 771: PRTG ALARM Sensor Ping core-sw-02 DOWN seit 5 Min
03:13 Gateway -> +49 555 0100 771: PRTG ALARM Sensor HTTP Intranet DOWN
03:15 Antwort von +49 555 0100 771: ACK {l34}
03:31 Antwort von +49 555 0100 771: Netzteil defekt, Switch laeuft auf einem. Brauche Ersatz, rufe {l36} an
03:33 Eskalation Stufe 2 -> +49 555 0100 780 ({p36})
03:35 Antwort von +49 555 0100 780: Bin wach. Ersatznetzteil liegt in {t8} im Lager, Schrank 4
03:58 Antwort von +49 555 0100 771: Hab es. {f36} danke
04:40 Gateway -> alle: PRTG OK Sensor Ping core-sw-02 UP
04:41 Antwort von +49 555 0100 771: Fertig. Bericht morgen. {l34}
""", "l34 l36 p36 t8",
     ["Alarmierung", "Rufbereitschaft", "Gateway", "PRTG ALARM", "Sensor Ping", "Netzteil", "Switch", "Eskalation"])

# ---------------------------------------------------------------------------------------------------------------
# meeting minutes
# ---------------------------------------------------------------------------------------------------------------

case("minutes-de-teilnehmer-klammern", "minutes", "de",
     "German minutes, attendees with company in brackets", "protokoll-kickoff.txt", """
Protokoll Kick-off Cloud-Migration
Datum: 01.12.2026, 10:00 bis 11:30 Uhr, Besprechungsraum 2.11 und Teams

Teilnehmer:
{p15} ({b6}), {p18} ({b6}), {p17} ({b6}, ab 10:30),
{p3} ({b2}), {p1} ({b2})
Entschuldigt: {p42} ({b6})
Protokoll: {p1}

TOP 1 Projektziele
Herr {l15} erläutert die Ziele: Räumung des Serverraums bis 30.06.2027, Ablösung der alten Hyper-V-Hosts.

TOP 2 Vorgehen
{b2} schlägt drei Wellen vor. Welle 1: Test und Entwicklung, Welle 2: Büroanwendungen, Welle 3: ERP.

Aufgaben
AP1: Inventarliste aus dem RVTools-Export liefern - {l17} bis 12.12.
AP2: Entwurf Netzkonzept - {l3} bis 19.12.
AP3: Klärung Lizenzmobilität mit dem Einkauf - {l18} bis 12.01.

Nächster Termin: 15.12.2026, 10:00 Uhr
""", "p15 p18 p17 p3 p1 p42 b6 b2 l15 l17 l3 l18",
     ["Protokoll", "Teilnehmer", "Entschuldigt", "Projektziele", "Serverraums", "Hyper-V-Hosts", "Welle 1",
      "Lizenzmobilität"])

case("minutes-en-action-items-table", "minutes", "en",
     "English minutes with an action table, owner column", "minutes-steering-2026-12.md", """
# Steering Committee, December 2026

**Present:** {p21} (chair), {p22}, {p43}, {p6} ({co3})
**Apologies:** {p23}
**Minutes:** {p24}

## 1. Status
Wave 1 is complete, 38 of 38 servers moved. Wave 2 is two weeks late because the second WAN link
to {t10} was delivered late.

## 2. Budget
Run cost is 4 percent above plan. {l22} asked for a forecast with reserved capacity.

## 3. Actions

| No | Action | Owner | Due |
|----|--------|-------|-----|
| 14 | Forecast with one year reservations | {l43} | 15 Jan |
| 15 | Decide on the DR region | {l21} | 22 Jan |
| 16 | Penetration test, scope and quote | {f6} ({b3}) | 29 Jan |
| 17 | Decommission plan for the old SAN | {l23} | 12 Feb |

Next meeting: 26 January 2027, 14:00
""", "p21 p22 p43 p6 co3 p23 p24 t10 l22 l43 l21 b3 l23",
     ["Steering Committee", "Present", "Apologies", "Minutes", "Budget", "Run cost", "Owner", "Penetration test"])

case("minutes-ru-protokol", "minutes", "ru",
     "Russian protocol with attendee list and decisions", "protokol-soveshchaniya.txt", """
ПРОТОКОЛ № 14
совещания по проекту переноса информационных систем в облако
г. {rt1}, 10 декабря 2026 г.

Присутствовали:
от Заказчика ({rco2}): {cn1} - директор по ИТ, {cn4} - главный бухгалтер;
от Исполнителя ({rco3}): {cn5} - руководитель проекта, {cn3} - ведущий инженер.

Слушали:
1. {cg5} - о ходе инвентаризации серверов. Обследовано 74 сервера из 90.
2. {cl4} - о требованиях к хранению первичных документов.

Решили:
1. Исполнителю завершить инвентаризацию до 20.12.2026. Ответственный: {cl3}.
2. Заказчику предоставить доступ к системе мониторинга Zabbix. Ответственный: {cl1}.
3. Вопрос о сроках хранения резервных копий вынести на следующее совещание.

Протокол вёл: {cn3}
""", "rt1 rco2 rb2 rco3 rb3 cn1 cn4 cn5 cn3 cg5 cl4 cl3 cl1",
     ["ПРОТОКОЛ", "совещания", "Присутствовали", "Заказчика", "Исполнителя", "Слушали", "Решили", "Ответственный"])

case("minutes-de-jour-fixe-kurz", "minutes", "de",
     "German jour fixe notes, initials and short action lines", "jour-fixe-kw50.txt", """
Jour fixe Infrastruktur KW 50

Anwesend: {i36}, {i37}, {i38}, {i39}; Gast: Hr. {l10} ({co5})

1. Storage
   - Neues Shelf ist geliefert, Einbau am Mittwoch ({l38}).
   - Altes Shelf geht an den Leasinggeber zurück, Datenlöschung nach BSI-Vorgabe ({l37}).
2. Virtualisierung
   - vSphere 8 Update 3 im Testcluster ohne Befund. Produktion nach dem Jahreswechsel.
   - Hr. {l10} stellt das Angebot für die Lizenzumstellung auf Subscription vor: 96 Cores, 3 Jahre.
3. Sonstiges
   - Urlaub: {l39} 21.12. bis 08.01., Vertretung {l36}.

Offene Punkte:
OP-31 Angebot prüfen                 {l36}   18.12.
OP-32 Löschprotokoll anfordern       {l37}   15.01.
OP-33 Wartungsvertrag USV verlängern {l38}   31.01.
""", "i36 i37 i38 i39 l10 co5 l38 l37 l39 l36",
     ["Jour fixe", "Anwesend", "Gast", "Storage", "Shelf", "Leasinggeber", "Datenlöschung", "Virtualisierung"])

case("minutes-en-workshop-notes", "minutes", "en",
     "workshop notes in prose, who said what", "workshop-notes-network.txt", """
Network workshop, day 2 - notes

Attendees were the same as on day 1 plus {p33} from the security team.

Morning session. {p12} walked us through the current WAN: 14 sites, MPLS from {co15}, two internet
breakouts. {l33} pointed out that the breakout in {t2} has no IPS and that all guest Wi-Fi traffic
passes the core. {f12} agreed and said the firewall refresh is budgeted for Q2.

Afternoon session. We compared SD-WAN with keeping MPLS plus a cloud on-ramp. {p2} of {co1} showed a
price indication for both. {l12} prefers SD-WAN but needs the board to agree, and the board member for IT,
Mrs {l41}, was not in the room.

Decisions: none yet.
To do: {f33} sends the firewall rule export; {f2} sends the SD-WAN bill of materials; {f12} books a slot
with Mrs {l41} before Christmas.
""", "p33 p12 co15 b15 l33 t2 p2 co1 l12 l41",
     ["Network workshop", "Attendees", "security team", "Morning session", "internet", "guest Wi-Fi", "SD-WAN",
      "cloud on-ramp"])

case("minutes-de-lenkungsausschuss", "minutes", "de",
     "German steering board minutes, titles and functions", "protokoll-lenkungsausschuss.txt", """
Ergebnisprotokoll Lenkungsausschuss "Rechenzentrumsumzug"
Sitzung 4 am 08.12.2026

Mitglieder
Dr. {p42}, Vorstand Finanzen und IT (Vorsitz)
Dipl.-Ing. {p40}, Bereichsleiter IT
{p41}, Leiterin Einkauf
{p5}, Projektleiterin des Dienstleisters

1 Projektstatus
Die Projektleiterin berichtet: Ampel gelb. Die Kündigung des alten Rechenzentrums in {t6} zum 31.03.
ist nur zu halten, wenn die Leitungen bis Ende Januar geschaltet sind.

2 Beschlüsse
B-07: Der Lenkungsausschuss gibt das Budget für die Überbrückungsleitung (9.800 EUR) frei.
B-08: Herr {l40} benennt bis 15.12. einen Stellvertreter für die Abnahmen.

3 Risiken
R-12: Lieferzeit der Glasfaserstrecke. Verantwortlich: Frau {l5}.

gez. {l42}        gez. {l5}
""", "p42 p40 p41 p5 t6 l40 l5 l42",
     ["Ergebnisprotokoll", "Rechenzentrumsumzug", "Mitglieder", "Vorstand Finanzen", "Bereichsleiter",
      "Leiterin Einkauf", "Projektleiterin", "Beschlüsse"])

case("minutes-ru-planerka", "minutes", "ru",
     "Russian weekly meeting notes with tasks per person", "planerka-14-12.txt", """
Планёрка отдела эксплуатации, 14.12.2026

Были: {cl1}, {cl3}, {cl5}, {cl6}. Не было: {cl2} (командировка в {rt2}).

Итоги недели
- {cl3}: закончил перенос почтовых ящиков, осталось 12 общих ящиков.
- {cl5}: заменил два диска в массиве, перестроение закончится во вторник.
- {cl6}: аудит прав доступа к файловому серверу, найдено 40 учётных записей уволенных сотрудников.

Задачи
1. Отключить найденные учётные записи - {cd5}, срок 16.12.
2. Подготовить отчёт для директора - {cg6} прошу сделать к пятнице.
3. Заказать пропуск в дата-центр для {cg3} и подрядчика.
4. Обновить схему сети после замены коммутаторов - {cl1}.

Следующая планёрка - 21.12, ведёт {cf3} {cp3}.
""", "cl1 cl3 cl5 cl6 cl2 rt2 cd5 cg6 cg3 cfp3",
     ["Планёрка", "отдела эксплуатации", "командировка", "Итоги недели", "почтовых ящиков", "массиве",
      "аудит прав доступа", "Задачи"])

case("minutes-en-raid-log", "minutes", "en", "RAID log extract from a project meeting", "raid-log-extract.csv", """
ID;Type;Description;Raised by;Owner;Due;Status
R-021;Risk;Licence audit by the database vendor during the migration window;{p22};{p21};2027-01-15;Open
R-022;Risk;Single engineer knows the AS/400 interface;{p23};{p23};2027-02-01;Open
A-040;Action;Order second Direct Connect port at the {t10} data centre;{p21};{p31};2026-12-18;In progress
A-041;Action;Get sign-off for the IP plan from {co1};{p31};{p2};2026-12-22;Open
I-009;Issue;Test tenant has no budget code, invoices bounce;{p22};{p43};2026-12-11;Closed
D-015;Decision;Backup stays on Veeam, no change of product in this project;{p21};Steering Committee;2026-12-01;Done
D-016;Decision;Hypercare is four weeks per wave, staffed by {b3};{p43};Steering Committee;2026-12-01;Done
""", "p22 p21 p23 t10 p31 co1 p2 p43 b3",
     ["Risk", "Raised by", "Owner", "Licence audit", "AS/400 interface", "Direct Connect", "Decision", "Veeam"])

case("minutes-mixed-de-en-architektur", "minutes", "mixed",
     "architecture board notes, German with English terms", "architekturboard-notizen.md", """
## Architekturboard 11.12.2026

Dabei: {f8}, {f9}, {f4}, {f17} (Kunde), später {f15} (Kunde)

### Thema 1: Landing Zone
{f8} zeigt das Hub-and-Spoke-Design. {f17} fragt, ob die Shared Services (AD, DNS, Patch) im Hub oder in
einem eigenen Spoke liegen. Entscheidung: eigener Spoke, der Hub bleibt "dumm".

### Thema 2: Identity
{f9}: Conditional Access braucht Entra ID P1 für alle 1.400 User. {f15} klärt das mit dem Einkauf.
Offene Frage von Herrn {l15}: Was passiert mit den Break-Glass-Accounts?

### Thema 3: Kosten
{f4} hat den Calculator aktualisiert, Reserved Instances sparen ca. 31 Prozent.

### To-dos
- [ ] {l8}: Design-Dokument v0.4 bis 18.12.
- [ ] {l17}: IP-Bereiche für die Spokes melden
- [ ] {l9}: Break-Glass-Konzept
""", "f8 f9 f4 f17 f15 l15 l8 l17 l9",
     ["Architekturboard", "Landing Zone", "Hub-and-Spoke-Design", "Shared Services", "Conditional Access",
      "Entra ID P1", "Break-Glass-Accounts", "Reserved Instances"])

case("minutes-de-abnahme", "minutes", "de",
     "German acceptance record with signatures", "abnahmeprotokoll-welle1.txt", """
Abnahmeprotokoll Welle 1 (Test- und Entwicklungssysteme)

Auftraggeber: {co8}, {st5} 21, 48996 {t7}
Auftragnehmer: {co12}
Ort und Datum der Abnahme: {t7}, 11.12.2026

Prüfer des Auftraggebers: {p7} (IT-Betrieb), {p34} (Anwendungsbetreuung LIMS)
Vertreter des Auftragnehmers: {p19}

Geprüfte Leistungen
1. 22 virtuelle Maschinen migriert und erreichbar                         abgenommen
2. Sicherung aller Maschinen im neuen Backup, Rücksicherung getestet     abgenommen
3. Überwachung in Checkmk eingerichtet                                    abgenommen mit Mangel
   Mangel M1: Alarmierung per SMS fehlt. Nachbesserung bis 18.12.2026.

Die Abnahme wird mit dem genannten Mangel erklärt.

____________________          ____________________
{l7}, Auftraggeber            {l19}, Auftragnehmer
""", "co8 b8 st5 t7 co12 b12 p7 p34 p19 l7 l19",
     ["Abnahmeprotokoll", "Entwicklungssysteme", "Auftraggeber", "Auftragnehmer", "Prüfer", "Anwendungsbetreuung",
      "LIMS", "Rücksicherung"])

case("minutes-en-control-retro", "minutes", "en", "control: retrospective notes without any name", "retro-notes.md", """
# Retrospective, Sprint 31 (Platform Team)

Facilitator: the Scrum Master. Notes: the Product Owner.

## What went well
- The Blue Green deployment of the API Gateway worked on the first try.
- The Database Team answered every review within a day.
- Pair Programming on the Terraform modules spread the knowledge.

## What did not go well
- The Change Advisory Board rejected two changes because the Risk Assessment was missing.
- The Staging environment was down for a day after the Certificate Authority rotation.
- Too many meetings on Wednesday.

## Actions
1. Add the Risk Assessment to the Definition of Done (Product Owner).
2. Automate the certificate rollout with Cert Manager (Platform Team).
3. Move the Architecture Review to Thursday (Scrum Master).

Mood of the team: Green, with a little Amber.
""", "",
     ["Retrospective", "Scrum Master", "Product Owner", "Blue Green", "API Gateway", "Database Team",
      "Pair Programming", "Certificate Authority"])

case("minutes-ru-akt-soveshchanie", "minutes", "ru",
     "Russian call summary sent after a video meeting", "itogi-sozvona.txt", """
Итоги созвона 09.12.2026 (видеоконференция, 40 минут)

Участники: {c1} ({rb1}), {c4} ({rb1}), {p25} и {p27} (подрядчик, {co12}).

1. Каналы связи. {l25} сообщил, что второй канал до дата-центра будет готов 22 декабря.
   {cf1} попросил прислать схему подключения до пятницы.
2. Лицензии. По словам {cg4}, лицензии Windows Server куплены по программе с правом переноса.
   {l27} проверит это по номеру соглашения.
3. Тестовая миграция. Договорились на 16 декабря, с 20:00. От заказчика дежурит {cl1},
   от подрядчика - {f27}.

Открытые вопросы: кто подписывает акт приёмки тестовой миграции? Предварительно - {cl4}.

Записал: {i25}
""", "c1 rb1 c4 p25 p27 co12 b12 l25 cg4 l27 cl1 cl4 i25",
     ["Итоги созвона", "видеоконференция", "Участники", "подрядчик", "Каналы связи", "дата-центра", "Лицензии",
      "Тестовая миграция"])

case("minutes-de-betriebsuebergabe", "minutes", "de",
     "German handover meeting, responsibilities matrix", "betriebsuebergabe.txt", """
Besprechung Betriebsübergabe ERP-Plattform, 14.12.2026

Teilnehmerkreis
Kunde:         Hr. {l19} (Leiter Anwendungen), Fr. {l20} (Basis), Hr. {l28} (Netz)
Dienstleister: Fr. {l9}, Hr. {l8}

Zuständigkeiten ab 01.01.2027
Bereich                 verantwortlich      Vertretung
Betriebssystem, Patch   Dienstleister       Hr. {l8}
SAP Basis               Fr. {l20}           Hr. {l19}
Datenbank HANA          Dienstleister       Fr. {l9}
Netz und Firewall       Hr. {l28}           Dienstleister
Berechtigungen          Fr. {l20}           keine

Vereinbarungen
- Das Betriebshandbuch wird von Fr. {l9} bis 22.12. geliefert und von Hr. {l19} freigegeben.
- Eskalationsweg: Service Desk, dann Hr. {l8}, dann die Geschäftsleitung des Dienstleisters.
- Der erste Service-Review findet im Februar statt.
""", "l19 l20 l28 l9 l8",
     ["Betriebsübergabe", "ERP-Plattform", "Teilnehmerkreis", "Dienstleister", "Zuständigkeiten", "Betriebssystem",
      "SAP Basis", "Betriebshandbuch"])

case("minutes-en-call-summary-bullets", "minutes", "en",
     "short call summary, surnames with Mr and Ms", "call-summary.txt", """
Call summary - licence true-up, 10 December

On the call: Ms {l22} and Mr {l23} for the customer, Mr {l11} for the reseller ({co5}), myself.

- Ms {l22} opened with the audit letter. The count is 212 cores of Oracle Database Enterprise Edition
  against 160 licensed.
- Mr {l23} said 48 of the cores are a DR cluster that never ran production. Mr {l11} doubts the vendor
  will accept that without logs.
- We agreed to pull the DBA_FEATURE_USAGE_STATISTICS from all instances before anyone answers the letter.
- Mr {l11} will ask for a 30 day extension. Ms {l22} wants every mail to the vendor copied to legal.
- Cloud angle: moving the two reporting databases to PostgreSQL would cut 32 cores. Mr {l23} likes it,
  timing is the problem.

Next call on 17 December, same time.
""", "l22 l23 l11 co5 b5",
     ["Call summary", "licence true-up", "reseller", "audit letter", "Oracle Database Enterprise Edition",
      "DR cluster", "DBA_FEATURE_USAGE_STATISTICS", "PostgreSQL"])

case("minutes-de-workshop-flipchart", "minutes", "de",
     "German workshop notes, names after colons and in lists", "workshop-mitschrift.txt", """
Mitschrift Workshop "Zielbild Arbeitsplatz", Tag 1

Moderation: {p16}
Fachbereiche: Vertrieb ({p39}), Produktion ({p38}), Personal ({p37})
IT: {p36}, {p34}

Erwartungen (Kartenabfrage)
{f39}: mobiles Arbeiten ohne VPN-Client
{f38}: Terminals in der Halle müssen offline weiterlaufen
{f37}: Bewerberdaten dürfen nicht in Teams landen
{f36}: weniger Images, mehr Autopilot

Ergebnisse
1. Notebook als Standardgerät, Thin Clients nur noch in der Produktion.
2. Intune ersetzt SCCM bis Ende 2027. Pilot im Vertrieb, 25 Geräte, Start im Februar.
3. Der Betriebsrat wird über Frau {l37} eingebunden.

Parkplatz: Druckkonzept, Telefonie am Empfang, WLAN in Halle 4.
""", "p16 p39 p38 p37 p36 p34 l37",
     ["Mitschrift", "Zielbild Arbeitsplatz", "Moderation", "Fachbereiche", "Vertrieb", "Produktion",
      "Kartenabfrage", "Autopilot"])

# ---------------------------------------------------------------------------------------------------------------
# configuration and log files
# ---------------------------------------------------------------------------------------------------------------

case("log-sshd-sudo", "config", "en", "sshd and sudo lines of an auth log, logins and hosts", "auth.log", """
Dec 11 06:58:01 bastion-{bl7}-01 sshd[20417]: Accepted publickey for {s21} from 198.51.100.77 port 51844 ssh2: ED25519 SHA256:k3Zp0Qe8
Dec 11 06:58:01 bastion-{bl7}-01 sshd[20417]: pam_unix(sshd:session): session opened for user {s21}(uid=1104) by (uid=0)
Dec 11 06:59:13 bastion-{bl7}-01 sudo:   {s21} : TTY=pts/0 ; PWD=/home/{s21} ; USER=root ; COMMAND=/usr/bin/systemctl restart haproxy
Dec 11 07:02:40 bastion-{bl7}-01 sshd[20511]: Failed password for invalid user {u23} from 203.0.113.9 port 40112 ssh2
Dec 11 07:02:44 bastion-{bl7}-01 sshd[20511]: Connection closed by invalid user {u23} 203.0.113.9 port 40112 [preauth]
Dec 11 07:10:22 bastion-{bl7}-01 sshd[20602]: Accepted password for {s31} from 10.14.2.31 port 60233 ssh2
Dec 11 07:10:59 bastion-{bl7}-01 sudo:   {s31} : user NOT in sudoers ; TTY=pts/1 ; PWD=/var/log ; USER=root ; COMMAND=/usr/bin/tail -f messages
Dec 11 07:15:03 bastion-{bl7}-01 CRON[20688]: pam_unix(cron:session): session opened for user root(uid=0) by (uid=0)
""", "bl7 s21 u23 s31",
     ["sshd", "Accepted publickey", "pam_unix", "session opened", "COMMAND", "systemctl restart haproxy",
      "Failed password", "sudoers"])

case("config-ldap-ldif", "config", "en", "LDIF export, DNs with names and a company domain", "users-export.conf", """
# extract of the directory, generated 2026-12-10
dn: CN={p15},OU=IT,OU=Benutzer,DC=corp,DC={bl6},DC=example
objectClass: user
cn: {p15}
sn: {l15}
givenName: {f15}
sAMAccountName: {s15}
userPrincipalName: {u15}@{d6}
title: Leiter IT-Infrastruktur
department: IT
manager: CN={p42},OU=Geschaeftsleitung,OU=Benutzer,DC=corp,DC={bl6},DC=example
memberOf: CN=GG-VPN-Admins,OU=Gruppen,DC=corp,DC={bl6},DC=example
memberOf: CN=Domain Admins,CN=Users,DC=corp,DC={bl6},DC=example

dn: CN=svc-backup,OU=Dienstkonten,DC=corp,DC={bl6},DC=example
objectClass: user
sAMAccountName: svc-backup
description: Veeam service account, owner {l18}
servicePrincipalName: HOST/backup01.corp.{d6}
""", "p15 l15 s15 u15 d6 bl6 p42 l18",
     ["objectClass", "givenName", "sAMAccountName", "userPrincipalName", "Leiter IT-Infrastruktur", "memberOf",
      "Domain Admins", "Dienstkonten"])

case("config-yaml-service-catalog", "config", "en",
     "service catalogue YAML with owner and contact fields", "catalog-info.yaml", """
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: order-intake
  description: Order intake API of the web shop
  annotations:
    pagerduty.com/service-id: P7XK2Q1
    {d11}/cost-centre: "7120"
  tags: [java, spring-boot, postgres]
  links:
    - url: https://wiki.{d11}/display/SHOP/Order+Intake
      title: Runbook
spec:
  type: service
  lifecycle: production
  owner: team-shop-backend
  maintainer: {p22}
  contacts:
    - name: {p23}
      role: Product Owner
      email: {u23}@{d11}
    - name: {p24}
      role: Tech Lead
      email: {u24}@{d11}
  dependsOn:
    - resource:default/orders-db
    - component:default/payment-gateway
""", "d11 p22 p23 u23 p24 u24",
     ["apiVersion", "Component", "annotations", "spring-boot", "Runbook", "lifecycle", "maintainer",
      "Product Owner"])

case("config-terraform-tags", "config", "en",
     "Terraform variables with Owner tags and a naming prefix", "terraform-prod.conf", """
# prod.tfvars - changed by {s8} on 2026-12-09, reviewed by {s3}
region      = "eu-de"
name_prefix = "{bl8}-prod"
vpc_cidr    = "10.60.0.0/16"

default_tags = {{
  Owner       = "{p7}"
  OwnerMail   = "{u7}@{d8}"
  CostCenter  = "CC-4410"
  Project     = "{b8} LIMS Migration"
  Environment = "Production"
  ManagedBy   = "Terraform"
}}

bastion_allowed_cidrs = ["198.51.100.0/27"]   # office {t7}

node_pools = {{
  general = {{ flavor = "s3.xlarge.4", min = 3, max = 6 }}
  memory  = {{ flavor = "m3.2xlarge.8", min = 2, max = 4 }}
}}

alarm_recipients = ["{u7}@{d8}", "it-betrieb@{d8}"]
""", "s8 s3 bl8 p7 u7 d8 b8 t7",
     ["region", "name_prefix", "vpc_cidr", "default_tags", "CostCenter", "Environment", "Production", "ManagedBy"])

case("log-windows-security-events", "config", "en",
     "Windows security events with domain accounts", "security-events.log", """
2026-12-12T03:14:07.512Z EventID=4624 Logon Type=10 TargetUserName={s19} TargetDomainName={B10} WorkstationName=NB-{L19}-07 IpAddress=10.31.4.118 LogonProcessName=User32
2026-12-12T03:14:09.004Z EventID=4672 SubjectUserName={s19} SubjectDomainName={B10} PrivilegeList=SeDebugPrivilege,SeBackupPrivilege
2026-12-12T03:20:41.870Z EventID=4625 Logon Type=3 TargetUserName={u20} TargetDomainName={B10} Status=0xC000006D FailureReason=Unknown user name or bad password. IpAddress=10.31.4.200
2026-12-12T03:20:44.112Z EventID=4740 TargetUserName={s20} TargetDomainName={B10} CallerComputerName=DC02 Message=A user account was locked out.
2026-12-12T03:31:00.300Z EventID=4728 MemberName=CN={r19},OU=Admins,DC={bl10},DC=local TargetUserName=Domain Admins SubjectUserName=administrator
2026-12-12T03:45:12.001Z EventID=1102 SubjectUserName={s19} Message=The audit log was cleared.
""", "s19 B10 L19 u20 s20 r19 bl10",
     ["EventID=4624", "Logon Type", "TargetUserName", "WorkstationName", "SeBackupPrivilege", "FailureReason",
      "CallerComputerName", "Domain Admins"])

case("config-nginx-server-name", "config", "en",
     "nginx site config with customer domain and a comment header", "portal.conf", """
# reverse proxy for the customer portal
# changed by {p31} 2026-11-30: HSTS and new upstream
# contact: {u31}@{d7}, on call +49 555 0100 912

upstream portal_backend {{
    server app01.int.{d7}:8443 max_fails=3 fail_timeout=30s;
    server app02.int.{d7}:8443 max_fails=3 fail_timeout=30s;
    keepalive 32;
}}

server {{
    listen 443 ssl http2;
    server_name portal.{d7} www.{d7};

    ssl_certificate     /etc/nginx/tls/{bl7}-wildcard.crt;
    ssl_certificate_key /etc/nginx/tls/{bl7}-wildcard.key;
    add_header Strict-Transport-Security "max-age=31536000" always;

    location / {{
        proxy_pass https://portal_backend;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }}
}}
""", "p31 u31 d7 bl7",
     ["reverse proxy", "upstream", "keepalive", "server_name", "ssl_certificate", "Strict-Transport-Security",
      "proxy_pass", "X-Forwarded-For"])

case("log-git-history", "config", "en", "git log output, authors, mails and commit subjects", "git-log.txt", """
commit 9f2c1ab77e04d1c5b8a3f6e2d4c9b1a0e7f55d21
Author: {p8} <{u8}@{d2}>
Date:   Wed Dec 9 17:41:03 2026 +0100

    hub network: add route table for the firewall subnet

    Reviewed-by: {p3} <{u3}@{d2}>

commit 51be07d9c2aa4f6e8b0d3c7a9e1f2b4c6d8e0a13
Author: {p17} <{a17}@users.noreply.git.{d6}>
Date:   Tue Dec 8 11:05:47 2026 +0100

    Merge branch 'feature/{s18}-dns-zones' into main

commit 0c44e1f3a5b79d2e6f8a1b3c5d7e9f0a2b4c6d8e
Author: {p18} <{u18}@{d6}>
Date:   Mon Dec 7 16:20:10 2026 +0100

    dns: private zones for corp.{d6}, forwarders as asked by {f15}

    Signed-off-by: {p18} <{u18}@{d6}>
    Co-developed-by: {l1}
""", "p8 u8 d2 p3 u3 p17 a17 d6 s18 p18 u18 l1",
     ["commit", "Author", "hub network", "route table", "firewall subnet", "Reviewed-by", "Merge branch",
      "private zones"])

case("config-crontab-mailto", "config", "de", "crontab with MAILTO and German comments", "crontab-backup.txt", """
# Crontab des Benutzers oracle auf db-{bl9}-03
# angelegt von {p40}, zuletzt geändert 03.12.2026 durch {s39}
SHELL=/bin/bash
PATH=/usr/local/bin:/usr/bin:/bin
MAILTO={u40}@{d9},dba-team@{d9}

# Vollsicherung jeden Sonntag 01:00 Uhr
0 1 * * 0   /opt/scripts/rman_full.sh PROD >> /var/log/rman/full.log 2>&1
# Inkrementell Montag bis Samstag
0 1 * * 1-6 /opt/scripts/rman_incr.sh PROD >> /var/log/rman/incr.log 2>&1
# Archivelogs alle 30 Minuten
*/30 * * * * /opt/scripts/rman_arch.sh PROD > /dev/null 2>&1
# Aufräumen alter Exporte, Wunsch von Frau {l41}
15 5 * * *  find /export/dumps -name '*.dmp' -mtime +14 -delete
# Bericht an die Revision, jeden Ersten
0 6 1 * *   /opt/scripts/report_audit.sh | mail -s "Sicherungsbericht" revision@{d9}
""", "bl9 p40 s39 u40 d9 l41",
     ["Crontab", "Benutzers oracle", "MAILTO", "Vollsicherung", "Inkrementell", "Archivelogs", "Aufräumen",
      "Sicherungsbericht"])

case("config-k8s-annotations", "config", "en", "Kubernetes manifest with annotations and labels", "deployment.yaml", """
apiVersion: apps/v1
kind: Deployment
metadata:
  name: invoice-renderer
  namespace: {bl9}-billing
  labels:
    app.kubernetes.io/name: invoice-renderer
    app.kubernetes.io/part-of: billing
    {d9}/owner: {s41}
  annotations:
    {d9}/contact: "{p41} <{u41}@{d9}>"
    {d9}/approved-by: "{l40}"
    kubernetes.io/change-cause: "CHG0031302 image 2.8.1"
spec:
  replicas: 3
  selector:
    matchLabels:
      app.kubernetes.io/name: invoice-renderer
  template:
    spec:
      imagePullSecrets:
        - name: registry-{bl9}
      containers:
        - name: app
          image: registry.{d9}/billing/invoice-renderer:2.8.1
          resources:
            limits: {{cpu: "2", memory: 2Gi}}
""", "bl9 d9 s41 p41 u41 l40",
     ["apiVersion", "Deployment", "namespace", "annotations", "change-cause", "replicas", "matchLabels",
      "imagePullSecrets"])

case("log-syslog-hostnames", "config", "en",
     "syslog of network devices, host names carry brand and town", "syslog-core.log", """
Dec 13 21:09:14 sw-{bl10}-{tl6}-core01 %LINK-3-UPDOWN: Interface TenGigabitEthernet1/0/48, changed state to down
Dec 13 21:09:15 sw-{bl10}-{tl6}-core01 %LINEPROTO-5-UPDOWN: Line protocol on Interface TenGigabitEthernet1/0/48, changed state to down
Dec 13 21:09:15 rt-{bl10}-{tl6}-wan01 %BGP-5-ADJCHANGE: neighbor 192.0.2.17 Down BGP Notification sent
Dec 13 21:09:16 rt-{bl10}-{tl6}-wan01 %BGP-3-NOTIFICATION: sent to neighbor 192.0.2.17 4/0 (hold time expired) 0 bytes
Dec 13 21:09:41 fw-{bl10}-{tl4}-01 CEF:0|Fortinet|Fortigate|7.2.8|0100032003|admin login|3|duser={s20} src=10.31.4.118 msg=Administrator {s20} logged in successfully from https
Dec 13 21:11:02 rt-{bl10}-{tl6}-wan01 %TRACK-6-STATE: 10 ip sla 10 reachability Up -> Down
Dec 13 21:11:03 rt-{bl10}-{tl6}-wan01 %SYS-5-CONFIG_I: Configured from console by {s19} on vty0 (10.31.4.118)
Dec 13 22:40:27 rt-{bl10}-{tl6}-wan01 %BGP-5-ADJCHANGE: neighbor 192.0.2.17 Up
""", "bl10 tl6 tl4 s20 s19",
     ["LINK-3-UPDOWN", "Interface TenGigabitEthernet1/0/48", "Line protocol", "ADJCHANGE", "neighbor",
      "Fortinet", "Fortigate", "Administrator"])

case("config-ini-monitoring", "config", "de",
     "INI file of a monitoring agent, German comments and contacts", "agent.ini", """
; Konfiguration des Überwachungsagenten
; Standort {t5}, gepflegt von {p36} (Tel. -417)

[global]
server = monitor01.{d6}
port = 6556
verschluesselung = ja
standort = {t5}

[kontakte]
primaer = {u36}@{d6}
sekundaer = {u38}@{d6}
eskalation = Leitstand, 24x7
kommentar = Herr {l38} ist nur werktags erreichbar

[pruefungen]
dateisystem_warnung = 80
dateisystem_kritisch = 90
dienste = Spooler, W32Time, MSSQLSERVER, VeeamBackupSvc
ereignisprotokoll = System, Application

[wartung]
; jeden zweiten Dienstag im Monat, Patchfenster
fenster = Di 22:00-02:00
verantwortlich = {l36}
""", "t5 p36 d6 u36 u38 l38 l36",
     ["Konfiguration", "Überwachungsagenten", "Standort", "verschluesselung", "Leitstand", "dateisystem_warnung",
      "Spooler", "MSSQLSERVER"])

case("config-ansible-inventory", "config", "en",
     "Ansible inventory, host names and vars with names", "inventory.yml", """
all:
  vars:
    ansible_user: {s8}
    ntp_servers: [ntp1.{d8}, ntp2.{d8}]
    admin_contact: "{p7}"
    smtp_relay: relay.{d8}
  children:
    lims:
      hosts:
        lims-app-01.{tl7}.{d8}: {{ansible_host: 10.60.10.11}}
        lims-app-02.{tl7}.{d8}: {{ansible_host: 10.60.10.12}}
        lims-db-01.{tl7}.{d8}:
          ansible_host: 10.60.20.11
          oracle_sid: LIMSP
          dba: {s34}
    fileservers:
      hosts:
        fs-{bl8}-01: {{ansible_host: 10.60.30.5, ansible_connection: winrm}}
      vars:
        ansible_user: {B8}\\svc_ansible
        share_owner: "{r9}"
""", "s8 d8 p7 tl7 s34 bl8 B8 r9",
     ["ansible_user", "ntp_servers", "admin_contact", "smtp_relay", "children", "hosts", "ansible_host",
      "oracle_sid"])

case("log-ad-audit-de", "config", "de", "German AD change report with accounts and groups", "ad-aenderungen.log", """
Bericht: Änderungen an privilegierten Gruppen, Zeitraum 07.12.2026 bis 13.12.2026
Domäne: ad.{d10}

Zeitpunkt            Aktion                  Objekt                              Ausgeführt von
07.12.2026 09:14:22  Mitglied hinzugefügt    Gruppe "Server-Admins": {s19}       {B10}\\{s15}
08.12.2026 16:40:05  Kennwort zurückgesetzt  Benutzer {u20}                      {B10}\\adm-{s19}
09.12.2026 08:02:51  Konto deaktiviert       Benutzer {u16} (Austritt)           {B10}\\svc-idm
10.12.2026 11:27:40  Mitglied entfernt       Gruppe "Domänen-Admins": {s16}      {B10}\\adm-{s19}
11.12.2026 13:55:09  GPO geändert            "Standard Kennwortrichtlinie"       {B10}\\{s15}
12.12.2026 07:30:00  Konto angelegt          Benutzer ext.{a10} (Dienstleister)  {B10}\\adm-{s19}

Hinweis: Konten mit dem Präfix adm- sind persönliche Administrationskonten.
""", "d10 s19 B10 s15 u20 u16 s16 a10",
     ["Bericht", "Änderungen", "privilegierten Gruppen", "Domäne", "Mitglied hinzugefügt", "Server-Admins",
      "Kennwort zurückgesetzt", "Austritt"])

case("config-json-cmdb-ci", "config", "en",
     "CMDB record as JSON with owner, site and support group", "ci-record.json", """
{{
  "sys_class_name": "cmdb_ci_win_server",
  "name": "{B11}-SQL-P03",
  "fqdn": "{bl11}-sql-p03.corp.{d11}",
  "ip_address": "10.44.8.23",
  "os": "Windows Server 2019 Datacenter",
  "cpu_count": 16,
  "ram_mb": 131072,
  "location": "{t10} DC, Hall B, Rack 14, U22",
  "company": "{co11}",
  "owned_by": "{p23}",
  "managed_by": "{p12}",
  "support_group": "Wintel Operations",
  "used_for": "Production",
  "comments": "SQL Server 2019 Enterprise, 3 instances. Do not patch without {l23}'s ok.",
  "attributes": {{
    "backup_policy": "Gold-35d",
    "cluster": "{B11}-SQLCL-02",
    "last_discovered": "2026-12-12 04:10:55"
  }}
}}
""", "B11 bl11 d11 t10 co11 p23 p12 l23",
     ["sys_class_name", "fqdn", "Windows Server 2019 Datacenter", "location", "owned_by", "managed_by",
      "Wintel Operations", "Production"])

case("config-ssh-config-hosts", "config", "en", "ssh client config and a hosts file extract", "ssh-and-hosts.cfg", """
# ~/.ssh/config of the migration engineer
Host jump-{bl6}
    HostName 198.51.100.140
    User {s3}
    IdentityFile ~/.ssh/id_ed25519_{bl6}
    ForwardAgent no

Host {bl6}-*
    ProxyJump jump-{bl6}
    User ansible

Host {a17}-nb
    HostName 10.14.7.88
    User {s17}

# /etc/hosts on the jump host
10.14.1.10   dc01.corp.{d6}        dc01
10.14.1.11   dc02.corp.{d6}        dc02
10.14.2.20   erp-app.corp.{d6}     erp-app
10.14.2.21   erp-db.corp.{d6}      erp-db
10.14.9.5    nas-{tl4}.corp.{d6}   nas-{tl4}    # archive, owner {l18}
""", "bl6 s3 a17 s17 d6 tl4 l18",
     ["HostName", "IdentityFile", "ForwardAgent", "ProxyJump", "ansible", "jump host", "erp-app", "archive"])

case("log-ru-1c-journal", "config", "ru", "Russian application log with user names", "zhurnal-registratsii.log", """
13.12.2026 08:01:14;Информация;Сеанс.Начало;Пользователь: {cn1};Компьютер: ws-{a25}-01;Приложение: Тонкий клиент
13.12.2026 08:03:40;Информация;Данные.Изменение;Пользователь: {cn4};Документ: Счёт на оплату № 4471
13.12.2026 08:15:02;Ошибка;Сеанс.Аутентификация;Пользователь: {cl5};Неверный пароль;Компьютер: 10.20.4.17
13.12.2026 08:15:31;Ошибка;Сеанс.Аутентификация;Пользователь: {cl5};Неверный пароль;Компьютер: 10.20.4.17
13.12.2026 08:16:05;Предупреждение;Доступ.Отказ;Пользователь: {cl5};Блокировка учётной записи
13.12.2026 08:40:12;Информация;Пользователи.Изменение;Администратор: {cn3};Объект: {cn5};Действие: разблокировка
13.12.2026 09:00:00;Информация;Фоновое задание.Запуск;Имя: Обмен с банком;Пользователь: Регламентное задание
13.12.2026 09:00:47;Ошибка;Фоновое задание.Ошибка;Имя: Обмен с банком;Текст: превышено время ожидания сервера sql-{a25}-02
""", "cn1 a25 cn4 cl5 cn3 cn5",
     ["Информация", "Сеанс.Начало", "Пользователь", "Тонкий клиент", "Счёт на оплату", "Неверный пароль",
      "Блокировка учётной записи", "Администратор"])

case("config-xml-backup-job", "config", "en",
     "backup job definition in XML with notification addresses", "backup-job.xml", """
<?xml version="1.0" encoding="UTF-8"?>
<BackupJob name="Daily-{B7}-FileServers" enabled="true">
  <Description>Created by {p21}, modified by {s31} on 2026-12-01</Description>
  <Repository>repo-{tl10}-01</Repository>
  <Schedule type="daily" start="22:30" retries="3"/>
  <Objects>
    <VM name="{bl7}-fs-01" host="esx-{tl10}-04.mgmt.{d7}"/>
    <VM name="{bl7}-fs-02" host="esx-{tl10}-05.mgmt.{d7}"/>
    <VM name="{bl7}-dfs-01" host="esx-{tl10}-05.mgmt.{d7}"/>
  </Objects>
  <Retention restorePoints="35" gfsWeekly="8" gfsMonthly="12"/>
  <Notification onSuccess="false" onWarning="true" onFailure="true">
    <Recipient>{u21}@{d7}</Recipient>
    <Recipient>{u31}@{d7}</Recipient>
    <Subject>[Backup] %JobName% %JobResult%</Subject>
  </Notification>
  <Credentials account="{B7}\\svc_veeam" description="service account, password owner: {l24}"/>
</BackupJob>
""", "B7 p21 s31 tl10 bl7 d7 u21 u31 l24",
     ["BackupJob", "Description", "Repository", "Schedule", "Retention", "restorePoints", "Notification",
      "Recipient"])

case("config-de-control-ini", "config", "de", "control: application INI with German keys, no name", "anwendung.ini", """
; Einstellungen der Auftragsverwaltung, Mandant Produktion
[Allgemein]
Sprache = Deutsch
Mandant = Produktion
Zeitzone = Europe/Berlin
Protokollstufe = Warnung

[Datenbank]
Treiber = PostgreSQL Unicode
Server = db-prod-01.intern
Port = 5432
Datenbankname = auftraege
Verbindungen = 40

[Schnittstellen]
Lagerverwaltung = aktiv
Finanzbuchhaltung = aktiv
Zollabwicklung = inaktiv
Versanddienstleister = Standard Paket, Express Kurier, Spedition Stückgut

[Sicherheit]
Anmeldung = Kerberos
Sitzungsdauer = 480
Kennwortrichtlinie = Unternehmensrichtlinie Version 3

[Druck]
Standarddrucker = Etikettendrucker Halle Nord
Lieferschein = Laser Wareneingang
""", "",
     ["Auftragsverwaltung", "Mandant Produktion", "Protokollstufe", "PostgreSQL Unicode", "Lagerverwaltung",
      "Finanzbuchhaltung", "Kerberos", "Etikettendrucker Halle Nord"])

case("log-en-control-kernel", "config", "en",
     "control: system log with daemons and product names only", "messages.log", """
Dec 14 02:00:01 app-prod-03 systemd[1]: Starting Daily Cleanup of Temporary Directories...
Dec 14 02:00:01 app-prod-03 systemd[1]: Started Daily Cleanup of Temporary Directories.
Dec 14 02:13:44 app-prod-03 kernel: Out of memory: Killed process 31877 (java) total-vm:18234112kB
Dec 14 02:13:45 app-prod-03 systemd[1]: tomcat.service: Main process exited, code=killed, status=9/KILL
Dec 14 02:13:50 app-prod-03 systemd[1]: tomcat.service: Scheduled restart job, restart counter is at 3.
Dec 14 02:13:51 app-prod-03 systemd[1]: Started Apache Tomcat Web Application Container.
Dec 14 02:14:20 app-prod-03 NetworkManager[911]: <info> device (ens192): carrier is ON
Dec 14 02:15:02 app-prod-03 chronyd[870]: Selected source 10.8.0.10 (Stratum 2)
Dec 14 02:20:10 app-prod-03 Zabbix Agent[1203]: active check "vfs.fs.size[/var,pfree]" is not supported
Dec 14 02:30:00 app-prod-03 Red Hat Insights[2210]: Upload of the Advisor report finished
""", "",
     ["Daily Cleanup of Temporary Directories", "Out of memory", "Main process exited", "Apache Tomcat",
      "NetworkManager", "Stratum 2", "Zabbix Agent", "Red Hat Insights"])

case("config-powershell-header", "config", "de",
     "PowerShell script header with German author block", "export-postfaecher.txt", """
<#
.SYNOPSIS
    Exportiert Postfachgrößen für die Migrationsplanung.
.NOTES
    Autor:        {p17}
    Abteilung:    IT-Betrieb, {co6}
    Erstellt:     02.12.2026
    Geändert:     09.12.2026 ({f18}: Filter für Funktionspostfächer)
    Freigabe:     {i15}
#>
param(
    [string]$Server = "exch-{bl6}-01.corp.{d6}",
    [string]$Ausgabe = "C:\\Temp\\postfaecher.csv"
)

$cred = Get-Credential -UserName "{B6}\\adm-{s17}" -Message "Exchange-Admin"
$sitzung = New-PSSession -ConfigurationName Microsoft.Exchange -ConnectionUri "http://$Server/PowerShell" -Credential $cred
Import-PSSession $sitzung | Out-Null
Get-Mailbox -ResultSize Unlimited | Get-MailboxStatistics |
    Select-Object DisplayName, TotalItemSize, ItemCount | Export-Csv $Ausgabe -NoTypeInformation -Encoding UTF8
# Rückfragen an {u17}@{d6}
""", "p17 co6 i15 bl6 d6 B6 s17 u17",
     ["SYNOPSIS", "Postfachgrößen", "Migrationsplanung", "Abteilung", "Funktionspostfächer", "Freigabe",
      "Get-Credential", "Exchange-Admin"])

# ---------------------------------------------------------------------------------------------------------------
# spreadsheets as text
# ---------------------------------------------------------------------------------------------------------------

case("sheet-de-serverinventar", "sheet", "de",
     "German server inventory, owner and site columns", "serverinventar.csv", """
Servername;Funktion;Betriebssystem;vCPU;RAM GB;Platte GB;Standort;Ansprechpartner;Kostenstelle;Bemerkung
{B6}-DC01;Domain Controller;Windows Server 2019;4;16;120;{t4};{p28};1000;FSMO-Rollen
{B6}-DC02;Domain Controller;Windows Server 2019;4;16;120;{t5};{p28};1000;
{B6}-FS01;Dateiserver;Windows Server 2016;8;32;4200;{t4};{p17};1000;DFS-Namespace
{B6}-ERP-APP;SAP Anwendungsserver;SLES 15 SP5;16;128;300;{t4};{p18};4100;Wartung nur sonntags
{B6}-ERP-DB;SAP HANA;SLES 15 SP5;32;512;2400;{t4};{p18};4100;zertifizierte Hardware
{B6}-CAD-LIC;Lizenzserver CAD;Windows Server 2012 R2;2;8;80;{t5};{l20}, {f20};2300;Altlast, Dongle
{B6}-MES01;Fertigungsleitsystem;Windows Server 2019;8;64;500;{t5};{l38};3100;24x7, Halle 2
{B6}-PRT01;Druckserver;Windows Server 2019;2;8;100;{t4};Service Desk;1000;
""", "B6 t4 t5 p28 p17 p18 l20 l38",
     ["Servername", "Funktion", "Betriebssystem", "Standort", "Ansprechpartner", "Kostenstelle", "Domain Controller",
      "Dateiserver"])

case("sheet-en-licence-list", "sheet", "en", "licence list as a markdown table, named users", "licence-overview.md", """
| Product | Edition | Metric | Qty | Assigned to | Contract owner | Renewal |
|---|---|---|---|---|---|---|
| Microsoft 365 | E3 | User | 1400 | all staff | {p22} | 2027-06-30 |
| Visio | Plan 2 | Named user | 3 | {p21}; {p23}; {p31} | {p22} | 2027-06-30 |
| Oracle Database | Enterprise | Processor | 80 | DB cluster {t10} | {p43} | 2027-03-31 |
| VMware vSphere | Foundation | Core | 512 | all hosts | {p43} | 2028-01-14 |
| AutoCAD | LT | Named user | 2 | {l24}, {l25} | {p22} | 2027-02-28 |
| Red Hat Enterprise Linux | Standard | Socket pair | 24 | Linux farm | {p43} | 2027-09-30 |
| Veeam Data Platform | Advanced | Instance | 300 | all VMs | reseller: {co3} | 2027-05-31 |

Notes: the three Visio seats are checked every quarter. {l25} left in November, the seat is free.
""", "p22 p21 p23 p31 t10 p43 l24 l25 co3 b3",
     ["Product", "Edition", "Named user", "Assigned to", "Contract owner", "Renewal", "Microsoft 365",
      "Red Hat Enterprise Linux"])

case("sheet-ru-inventar", "sheet", "ru", "Russian server list with responsible persons", "perechen-serverov.csv", """
Имя сервера;Назначение;ОС;ЦП;ОЗУ, ГБ;Диск, ГБ;Площадка;Ответственный;Подразделение;Примечание
srv-1c-01;Сервер приложений 1С;Windows Server 2019;16;128;400;{rt1};{cn1};Бухгалтерия;кластер
srv-1c-02;Сервер приложений 1С;Windows Server 2019;16;128;400;{rt1};{cn1};Бухгалтерия;кластер
srv-sql-01;СУБД MS SQL 2019;Windows Server 2019;24;256;2000;{rt1};{cn3};ИТ;Always On
srv-fs-01;Файловый сервер;Windows Server 2016;8;32;6000;{rt2};{cn5};Общий;квоты включены
srv-mail-01;Почта;Astra Linux 1.7;8;64;1500;{rt1};{cn5};ИТ;
srv-dc-01;Контроллер домена;Windows Server 2019;4;16;120;{rt1};{cn3};ИТ;
srv-dc-02;Контроллер домена;Windows Server 2019;4;16;120;{rt2};{cn3};ИТ;
srv-skud-01;СКУД и видеонаблюдение;Windows 10;4;16;8000;{rt2};{cl6} (охрана);АХО;не переносить
""", "rt1 rt2 cn1 cn3 cn5 cl6",
     ["Имя сервера", "Назначение", "Площадка", "Ответственный", "Подразделение", "Примечание",
      "Сервер приложений", "Контроллер домена"])

case("sheet-de-kontaktliste", "sheet", "de",
     "German contact list, phone and mail next to roles", "kontaktliste-projekt.tsv", """
Rolle\tName\tFirma\tTelefon\tE-Mail\tErreichbarkeit
Projektleiter Kunde\t{p15}\t{co6}\t+49 555 0100-212\t{u15}@{d6}\tMo-Fr 8-17
Stellv. Projektleiter\t{p18}\t{co6}\t+49 555 0100-214\t{u18}@{d6}\tMo-Do 8-15
Netzwerk\t{p28}\t{co6}\t+49 555 0100-230\t{u28}@{d6}\tMo-Fr 7-16
Projektleiter Dienstleister\t{p5}\t{co2}\t+49 555 0199-10\t{u5}@{d2}\tMo-Fr 9-18
Architekt\t{p8}\t{co2}\t+49 555 0199-14\t{u8}@{d2}\tMo-Fr 9-18
Leitungsprovider\t{p16}\t{co15}\t+49 555 0177-300\tgk-service@{d15}\t24x7 über Hotline
Datenschutzbeauftragter\t{p44}\textern\t+49 555 0133-7\tdatenschutz@{d6}\tnach Vereinbarung
Betriebsrat\t{p19}\t{co6}\t+49 555 0100-290\tbetriebsrat@{d6}\tDi und Do
""", "p15 co6 b6 u15 d6 p18 u18 p28 u28 p5 co2 u5 d2 p8 u8 p16 co15 d15 p44 p19",
     ["Rolle", "Firma", "Telefon", "Erreichbarkeit", "Projektleiter Kunde", "Architekt", "Leitungsprovider",
      "Datenschutzbeauftragter"])

case("sheet-en-application-portfolio", "sheet", "en",
     "application portfolio with business owners", "application-portfolio.csv", """
App ID,Application,Vendor,Business owner,IT owner,Users,Criticality,Hosting,Migration path,Wave
A001,SAP ECC 6.0,SAP,{p22},{p21},640,High,On premises {t10},Rehost,3
A002,Salesforce,Salesforce,{p41},{p31},210,Medium,SaaS,Retain,-
A003,Warehouse Control (WCS),{co1},{p23},{p31},85,High,On premises {t2},Replatform,2
A004,Time Recording,in-house ({l33}),{p41},{p33},1400,Low,On premises {t10},Retire,1
A005,SharePoint 2016,Microsoft,{p22},{p24},900,Medium,On premises {t10},Repurchase,1
A006,Customs Filing,{b3},{p23},{p33},12,High,Hosted by vendor,Retain,-
A007,Jira and Confluence,Atlassian,{p21},{p24},160,Low,On premises {t10},Repurchase,1
A008,Tableau Server,Salesforce,{p22},{p25},75,Medium,On premises {t10},Rehost,2
""", "p22 p21 t10 p41 p31 co1 p23 t2 l33 p33 p24 b3 p25",
     ["Application", "Vendor", "Business owner", "IT owner", "Criticality", "Hosting", "Migration path", "Rehost"])

case("sheet-ru-kontakty", "sheet", "ru",
     "Russian contact table with patronymics and extensions", "kontakty-proekta.md", """
| Роль | ФИО | Организация | Телефон | Почта |
|---|---|---|---|---|
| Руководитель проекта | {cl1} {cf1} {cp1} | {rco2} | +7 (555) 010-10-01, доб. 101 | {u25}@{d10} |
| Главный бухгалтер | {cl4} {cf4} {cp4} | {rco2} | доб. 140 | buh@{d10} |
| Администратор сети | {cl3} {cf3} {cp3} | {rco2} | доб. 117 | {s27}@{d10} |
| Инженер подрядчика | {cl5} {cf5} {cp5} | {rco3} | +7 (555) 010-45-67 | support@{d12} |
| Менеджер провайдера | {cl6} {cf6} {cp6} | {rco1} | +7 (555) 010-77-00 | b2b@{d13} |

Примечание: по вопросам пропусков на площадку в {rtp1} обращаться к {cd3}, заявка за два рабочих дня.
""", "cl1 rco2 rb2 u25 d10 cl4 cl3 s27 cl5 rco3 d12 cl6 rco1 d13 rt1",
     ["Роль", "ФИО", "Организация", "Телефон", "Почта", "Руководитель проекта", "Главный бухгалтер",
      "Администратор сети"])

case("sheet-de-kostenstellen", "sheet", "de",
     "German cost centre list with responsible managers", "kostenstellen.csv", """
Kostenstelle;Bezeichnung;Verantwortlich;Stellvertretung;Standort;IT-Budget 2027 EUR;Cloud-Anteil
1000;Geschäftsführung;{r42};;{t6};18.000;10 %
1100;Finanzen und Controlling;{r41};{r39};{t6};64.000;40 %
2300;Konstruktion;{r20};{r34};{t7};212.000;25 %
3100;Fertigung Halle 1-3;{r38};{r36};{t7};148.000;5 %
3200;Qualitätssicherung;{r37};;{t7};41.000;30 %
4100;IT-Betrieb;{r40};{r35};{t6};890.000;55 %
4200;IT-Projekte;{r40};{r35};{t6};420.000;80 %
5000;Vertrieb Inland;{r44};;{t6};55.000;60 %
Summe;;;;;1.848.000;
""", "r42 r41 r39 r20 r34 r38 r36 r37 r40 r35 r44 t6 t7",
     ["Kostenstelle", "Bezeichnung", "Verantwortlich", "Stellvertretung", "Geschäftsführung",
      "Finanzen und Controlling", "Konstruktion", "Qualitätssicherung"])

case("sheet-en-rvtools-extract", "sheet", "en",
     "RVTools style VM list, annotations and folders with names", "vinfo-extract.tsv", """
VM\tPowerstate\tCPUs\tMemory\tProvisioned MiB\tOS according to the configuration file\tCluster\tFolder\tAnnotation
{bl11}-app-014\tpoweredOn\t4\t16384\t204800\tMicrosoft Windows Server 2019 (64-bit)\tCL-{T10}-PROD\t/Prod/ERP\tOwner: {p23}
{bl11}-app-015\tpoweredOn\t4\t16384\t204800\tMicrosoft Windows Server 2019 (64-bit)\tCL-{T10}-PROD\t/Prod/ERP\tOwner: {p23}
{bl11}-sql-p03\tpoweredOn\t16\t131072\t2097152\tMicrosoft Windows Server 2019 (64-bit)\tCL-{T10}-PROD\t/Prod/DB\tDBA {l12}, do not snapshot
test-{a24}-01\tpoweredOff\t2\t4096\t61440\tUbuntu Linux (64-bit)\tCL-{T10}-TEST\t/Test/Sandbox/{s24}\ttemp, delete after 2026-12-31
{bl11}-lnx-007\tpoweredOn\t8\t32768\t512000\tRed Hat Enterprise Linux 8 (64-bit)\tCL-{T10}-PROD\t/Prod/Web\tcontact {u31}@{d11}
template-w2k22\tpoweredOff\t2\t8192\t81920\tMicrosoft Windows Server 2022 (64-bit)\tCL-{T10}-TEST\t/Templates\tbuilt by {l24}
""", "bl11 T10 p23 l12 a24 s24 u31 d11 l24",
     ["Powerstate", "Provisioned MiB", "Cluster", "Folder", "Annotation", "poweredOn", "Microsoft Windows Server 2019",
      "Red Hat Enterprise Linux 8"])

case("sheet-ru-licenzii", "sheet", "ru", "Russian licence register with holders", "reestr-litsenziy.csv", """
№;Программный продукт;Тип лицензии;Кол-во;Закреплено за;Договор;Срок действия;Поставщик
1;1С:Предприятие 8.3, сервер;бессрочная;2;серверы приложений;Д-114/2021;бессрочно;{rco3}
2;1С:Предприятие 8.3, клиент;бессрочная;150;бухгалтерия, склад;Д-114/2021;бессрочно;{rco3}
3;Kaspersky Endpoint Security;подписка;400;все рабочие места;Д-77/2026;31.08.2027;{rco3}
4;Microsoft SQL Server 2019 Standard;на ядро;24;srv-sql-01;Д-12/2020;бессрочно;ИП {cn5}
5;КриптоПро CSP;бессрочная;12;{cl4}, {cl1} и ещё 10 чел.;Д-31/2023;бессрочно;ИП {cn5}
6;AutoCAD;именная;1;{c6};Д-90/2025;14.03.2027;{rco3}
7;Veeam Backup;подписка;20;все виртуальные машины;Д-77/2026;31.08.2027;{rco3}

Ответственный за учёт: {c3}. Проверено 01.12.2026.
""", "rco3 rb3 cn5 cl4 cl1 c6 c3",
     ["Программный продукт", "Тип лицензии", "Закреплено за", "Договор", "Срок действия", "Поставщик",
      "Kaspersky Endpoint Security", "КриптоПро CSP"])

case("sheet-de-arbeitsplatzliste", "sheet", "de",
     "German asset list, device names carry surnames", "geraeteliste.csv", """
Inventarnr;Gerätename;Typ;Modell;Benutzer;Abteilung;Raum;Anschaffung;Status
100231;NB-{L36}-01;Notebook;ThinkPad T14 Gen 4;{p36};IT;1.12;03/2024;aktiv
100232;NB-{L37}-01;Notebook;ThinkPad T14 Gen 4;{p37};Personal;2.04;03/2024;aktiv
100240;WS-{L20}-02;Workstation;Precision 5860;{p20};Konstruktion;3.21;09/2023;aktiv
100241;WS-KONSTR-07;Workstation;Precision 5860;Poolgerät;Konstruktion;3.21;09/2023;aktiv
100255;NB-{L39}-01;Notebook;Latitude 7440;{p39};Controlling;2.11;01/2025;Ausgabe 01.01.
100260;TC-HALLE2-14;Thin Client;Wyse 5070;Schichtbetrieb;Fertigung;Halle 2;06/2022;aktiv
100261;NB-LEIH-03;Notebook;ThinkPad L14;Leihgerät, zuletzt {l34};IT;1.12;06/2022;Lager
100270;MFP-EG-01;Multifunktionsgerät;imageRUNNER C3826;alle;Empfang;EG;11/2023;aktiv
""", "L36 p36 L37 p37 L20 p20 L39 p39 l34",
     ["Inventarnr", "Gerätename", "Benutzer", "Abteilung", "Anschaffung", "Notebook", "Workstation", "Poolgerät"])

case("sheet-mixed-migration-waves", "sheet", "mixed",
     "wave plan, English heads and German remarks", "wave-plan.csv", """
Wave;System;Owner;Tester;Cutover;Downtime;Bemerkung
1;Intranet (Typo3);{p9};{p4};2027-01-16;2 h;keine Abhängigkeiten
1;Zeiterfassung;{p7};{p34};2027-01-16;4 h;Terminals in {t7} prüfen
2;Fileserver;{p10};{p7};2027-02-06;8 h;Robocopy-Delta am Vorabend, {l10} vor Ort
2;Druckserver;{p10};{p34};2027-02-06;1 h;Treiber neu paketieren
3;LIMS App;{p7};Labor ({l44});2027-03-13;12 h;Validierung nach GxP, Freigabe durch QS
3;LIMS DB (Oracle 19c);{p8};{p7};2027-03-13;12 h;Data Guard, Switchover statt Export
4;SAP (Hosting bei {b12});-;-;-;-;bleibt beim Hoster, nur Netzanbindung
""", "p9 p4 p7 p34 t7 p10 l10 l44 p8 b12",
     ["Wave", "Owner", "Tester", "Cutover", "Downtime", "Bemerkung", "Zeiterfassung", "Druckserver"])

case("sheet-ru-raspredelenie-dostupov", "sheet", "ru",
     "Russian access matrix, logins next to surnames", "matritsa-dostupa.tsv", """
Сотрудник\tУчётная запись\tОтдел\tФайловый сервер\t1С\tVPN\tПочта\tСогласовал
{cn1}\t{s25}\tДирекция\tчтение\tполный\tда\tда\t-
{cn2}\t{s26}\tИБ\tаудит\tнет\tда\tда\t{cl1}
{cn3}\t{s27}\tИТ\tполный\tадминистратор\tда\tда\t{cl1}
{cn4}\t{ct4}\tБухгалтерия\tзапись\tполный\tнет\tда\t{cl1}
{cn6}\t{ct6}\tОтдел кадров\tзапись\tкадры\tнет\tда\t{cl2}
Подрядчик ({rb3})\text-{s25}2\t-\tнет\tнет\tда, до 31.03\tнет\t{cl2}
Стажёр\ttemp01\tИТ\tчтение\tнет\tнет\tда\t{cl3}

Матрицу ведёт отдел ИБ. Изменения - только по заявке с согласованием руководителя.
""", "cn1 s25 cn2 s26 cn3 s27 cn4 ct4 cn6 ct6 rb3 cl1 cl2 cl3",
     ["Сотрудник", "Учётная запись", "Отдел", "Файловый сервер", "Согласовал", "Дирекция", "Бухгалтерия",
      "Отдел кадров"])

case("sheet-en-control-flavors", "sheet", "en",
     "control: sizing table with product and role words only", "sizing-table.csv", """
Tier,Role,Operating System,Instance Family,vCPU,Memory GiB,Disk Type,Disk GiB,Count,Availability
Web,Reverse Proxy,Ubuntu Server 22.04,General Purpose,2,8,Standard SSD,80,2,Zone Redundant
Web,Application Gateway,Managed Service,Standard v2,-,-,-,-,1,Zone Redundant
App,Java Application Server,Red Hat Enterprise Linux 9,Memory Optimized,8,64,Premium SSD,200,4,Availability Set
App,Message Broker,Red Hat Enterprise Linux 9,General Purpose,4,16,Premium SSD,500,3,Availability Set
Data,Oracle Database,Oracle Linux 8,Memory Optimized,16,256,Ultra Disk,4000,2,Data Guard
Data,Redis Cache,Managed Service,Premium,-,26,-,-,1,Zone Redundant
Mgmt,Jump Host,Windows Server 2022,Burstable,2,8,Standard SSD,128,1,None
Mgmt,Backup Proxy,Windows Server 2022,Storage Optimized,8,32,Standard HDD,8000,1,None
""", "",
     ["Operating System", "Instance Family", "Reverse Proxy", "Application Gateway", "Memory Optimized",
      "Message Broker", "Availability Set", "Jump Host"])

case("sheet-de-rufbereitschaft", "sheet", "de",
     "German on-call plan, surnames only per week", "bereitschaftsplan.md", """
# Rufbereitschaft 1. Quartal 2027

| KW | von | bis | 1st Line | 2nd Line Server | 2nd Line Netz | Führungskraft |
|----|-----|-----|----------|-----------------|---------------|---------------|
| 1 | 04.01. | 10.01. | {l34} | {l36} | {l28} | {l40} |
| 2 | 11.01. | 17.01. | {l39} | {l38} | {l28} | {l40} |
| 3 | 18.01. | 24.01. | {l34} | {l17} | {l30} | {l15} |
| 4 | 25.01. | 31.01. | {l35} | {l36} | {l30} | {l15} |
| 5 | 01.02. | 07.02. | {l39} | {l38} | {l28} | {l40} |

Tausch nur nach Absprache mit Frau {l35} (Planung). Das Bereitschaftstelefon wird montags um 8 Uhr
im Leitstand übergeben. Bei Krankheit springt die Führungskraft der Woche ein.
""", "l34 l36 l28 l40 l39 l38 l17 l30 l15 l35",
     ["Rufbereitschaft", "Quartal", "1st Line", "2nd Line Server", "2nd Line Netz", "Führungskraft", "Tausch",
      "Bereitschaftstelefon"])

case("sheet-ru-oborudovanie", "sheet", "ru",
     "Russian hardware list with rooms and keepers", "oborudovanie-servernoy.csv", """
Инв. номер;Наименование;Модель;Серийный номер;Стойка;Юнит;Помещение;Материально ответственный;Год
00451;Сервер;Dell PowerEdge R740;7XK2Q13;A1;10-11;{rt1}, серверная 1;{cn3};2019
00452;Сервер;Dell PowerEdge R740;7XK2Q14;A1;12-13;{rt1}, серверная 1;{cn3};2019
00460;СХД;Huawei OceanStor 5300 V5;21023598;A2;20-25;{rt1}, серверная 1;{cn3};2020
00471;Коммутатор ядра;Cisco Catalyst 9500;FDO2331;A3;40;{rt1}, серверная 1;{cn1};2021
00472;Коммутатор ядра;Cisco Catalyst 9500;FDO2332;A3;41;{rt1}, серверная 1;{cn1};2021
00480;Межсетевой экран;FortiGate 200F;FG200F44;A3;38;{rt1}, серверная 1;{cn2};2022
00490;ИБП;APC Smart-UPS 10 кВА;AS2104;-;-;{rt1}, щитовая;{cn5};2018
00495;Ленточная библиотека;HPE MSL2024;DEC441;B1;5-8;{rt2}, архив;{cn5};2017
""", "rt1 rt2 cn3 cn1 cn2 cn5",
     ["Инв. номер", "Наименование", "Серийный номер", "Стойка", "Помещение", "Материально ответственный",
      "Коммутатор ядра", "Межсетевой экран"])

# ---------------------------------------------------------------------------------------------------------------
# firewall rule tables
# ---------------------------------------------------------------------------------------------------------------

case("fw-en-rule-export-csv", "firewall", "en",
     "firewall rule export, object names carry brand and site", "fw-policy-export.csv", """
id,name,srcintf,dstintf,srcaddr,dstaddr,service,action,comments
101,ALLOW-ERP-TO-DB,ZONE-APP,ZONE-DB,GRP-{B7}-ERP-APP,HOST-{B7}-ORA-P01,TCP-1521,accept,requested by {p21} CHG0048700
102,ALLOW-{T10}-TO-{T2}-SMB,ZONE-{T10}-LAN,ZONE-WAN,NET-{T10}-CLIENTS,HOST-{B7}-FS-02,SMB,accept,file migration {s31}
103,ALLOW-BACKUP,ZONE-SRV,ZONE-BACKUP,all,HOST-VEEAM-REPO,TCP-2500-3300,accept,veeam data movers
104,ALLOW-ADMIN-SSH,ZONE-MGMT,ZONE-SRV,HOST-JUMP-01,GRP-LINUX,SSH,accept,requested by {l23} on behalf of {co1}
105,ALLOW-{B1}-SUPPORT,ZONE-VPN,ZONE-APP,NET-{B1}-VPN-POOL,HOST-WCS-01,RDP,accept,vendor remote support until 2027-03-31
106,TEMP-{L24}-TEST,ZONE-MGMT,ZONE-DMZ,HOST-NB-{L24},all,ALL,accept,TEMP remove after test ({f24})
199,DENY-ALL,any,any,all,all,ALL,deny,cleanup rule
""", "B7 p21 T10 T2 s31 l23 co1 B1 L24",
     ["srcintf", "dstintf", "service", "ALLOW-ERP-TO-DB", "ZONE-APP", "TCP-1521", "accept", "requested by"])

case("fw-de-freischaltungsantrag", "firewall", "de",
     "German firewall request form with applicants", "freischaltungsantrag.txt", """
Antrag auf Firewall-Freischaltung Nr. 2026-0412

Antragsteller:     {p18}, IT-Betrieb
Fachlich verantwortlich: {p20}, Konstruktion
Genehmigt durch:   {p28} (Netzwerk), {p15} (Informationssicherheit)
Gültig bis:        30.06.2027

Nr  Quelle                       Ziel                          Protokoll/Port   Begründung
1   10.14.30.0/24 (CAD-Clients)  10.14.2.40 (Lizenzserver)     TCP 27000-27009  FlexLM
2   10.14.30.0/24 (CAD-Clients)  10.60.5.10 (PDM in der Cloud) TCP 443          PDM-Zugriff
3   10.60.5.10                   10.14.2.21 (ERP-DB)           TCP 30015        Stücklistenabgleich
4   198.51.100.64/28 ({b1})      10.14.2.40                    TCP 3389         Fernwartung Hersteller

Hinweis von Herrn {l28}: Regel 4 nur über den Jump-Server und mit Zeitfenster. Frau {l20} meldet die
Wartungstermine jeweils zwei Tage vorher an.
""", "p18 p20 p28 p15 b1 l28 l20",
     ["Antrag", "Firewall-Freischaltung", "Antragsteller", "Fachlich verantwortlich", "Genehmigt durch", "Quelle",
      "Lizenzserver", "Begründung"])

case("fw-ru-pravila", "firewall", "ru", "Russian firewall rule table with requesters", "pravila-mse.csv", """
№;Имя правила;Зона источника;Источник;Зона назначения;Назначение;Порт;Действие;Комментарий
1;1C-CLIENTS;LAN;10.20.4.0/23;SRV;srv-1c-01, srv-1c-02;TCP 1540-1541, 1560-1591;разрешить;заявка 48100, {cl1}
2;SQL-FROM-1C;SRV;srv-1c-01, srv-1c-02;DB;srv-sql-01;TCP 1433;разрешить;заявка 48100, {cl1}
3;BANK-CLIENT;LAN;10.20.4.55 (ПК {cg4});INET;198.51.100.200;TCP 443;разрешить;банк-клиент, просила {cl4}
4;VPN-{B12};VPN;10.99.0.0/24;SRV;10.20.10.0/24;TCP 22, 3389;разрешить;подрядчик {rco3}, до 31.03.2027
5;FILIAL-{T9};WAN;10.30.0.0/16;SRV;srv-fs-01;TCP 445;разрешить;филиал, согласовал {cl3}
6;MGMT-OUT;MGMT;10.20.0.0/28;INET;любой;TCP 443;разрешить;обновления
7;DENY-ANY;любая;любой;любая;любой;любой;запретить;правило по умолчанию
""", "cl1 cg4 cl4 B12 rco3 rb3 T9 cl3",
     ["Имя правила", "Зона источника", "Источник", "Назначение", "Действие", "Комментарий", "разрешить",
      "банк-клиент"])

case("fw-en-asa-config", "firewall", "en",
     "ASA style configuration with object names and remarks", "asa-running-config.cfg", """
hostname fw-{bl11}-{tl10}-01
domain-name {d11}
!
object network OBJ-{B11}-HQ-LAN
 subnet 10.44.0.0 255.255.248.0
object network OBJ-{B3}-SUPPORT
 subnet 198.51.100.96 255.255.255.240
 description remote support {co3}
object-group network GRP-DBA-WORKSTATIONS
 network-object host 10.44.3.21
 description {l12} and {l23} desktops
!
access-list OUTSIDE_IN remark --- requested by {p24}, ticket REQ-55102 ---
access-list OUTSIDE_IN extended permit tcp object OBJ-{B3}-SUPPORT host 10.44.8.23 eq 3389
access-list INSIDE_OUT remark --- cloud migration, {s31} 2026-12-02 ---
access-list INSIDE_OUT extended permit tcp object OBJ-{B11}-HQ-LAN 10.60.0.0 255.255.0.0 eq 443
access-list INSIDE_OUT extended deny ip any any log
!
username {s24} privilege 15
username {s31} privilege 15
snmp-server contact {u24}@{d11}
snmp-server location {t10} DC Hall B Rack 2
""", "bl11 tl10 d11 B11 B3 co3 l12 l23 p24 s31 s24 u24 t10",
     ["hostname", "domain-name", "object network", "subnet", "object-group", "access-list", "remark",
      "extended permit tcp"])

case("fw-de-regelwerk-review", "firewall", "de",
     "German rule review as a markdown table with findings", "regelwerk-review.md", """
# Review Firewall-Regelwerk, Standort {t6}

Prüfer: {p40}, Datum 09.12.2026. Stichprobe: 40 von 312 Regeln.

| Regel | Name | Quelle | Ziel | Dienst | Befund | Maßnahme | Wer |
|---|---|---|---|---|---|---|---|
| 17 | Any-to-DMZ | any | DMZ-Web | any | zu weit | auf 80/443 einschränken | {l35} |
| 48 | {b5}-Fernwartung | 198.51.100.32/29 | SRV-Alle | RDP, SSH | Vertrag beendet | löschen | {l35} |
| 73 | Test-{l36} | 10.31.7.14 | any | any | Testregel von 2023 | löschen | {l36} |
| 102 | SAP-Router | SAP-Support | SAP-Router-01 | 3299 | in Ordnung | keine | - |
| 140 | Drucker-{t7} | NET-{T7}-Print | Printserver | 9100, 515 | Standort geschlossen | löschen | {l39} |
| 201 | Backup-Replica | Veeam-Proxy | Repo-{T1} | 2500-3300 | in Ordnung | keine | - |

Ergebnis: 4 von 40 Regeln sind zu löschen oder einzuschränken. Wiedervorlage bei Herrn {l40} am 15.01.
""", "t6 p40 l35 b5 l36 t7 T7 l39 T1 l40",
     ["Review", "Firewall-Regelwerk", "Prüfer", "Stichprobe", "Befund", "Maßnahme", "Any-to-DMZ", "Testregel"])

case("fw-en-security-groups-json", "firewall", "en",
     "cloud security group rules as JSON with descriptions", "security-groups.json", """
{{
  "security_groups": [
    {{
      "name": "sg-{bl8}-lims-app",
      "description": "LIMS application servers, owner {p7}",
      "rules": [
        {{"direction": "ingress", "protocol": "tcp", "port": "8443", "remote_ip": "10.60.0.0/16",
          "description": "users via load balancer"}},
        {{"direction": "ingress", "protocol": "tcp", "port": "22", "remote_ip": "10.60.250.4/32",
          "description": "bastion, requested by {u8}@{d2}"}},
        {{"direction": "egress", "protocol": "tcp", "port": "1521", "remote_group": "sg-{bl8}-lims-db",
          "description": "Oracle listener"}}
      ]
    }},
    {{
      "name": "sg-{bl8}-lims-db",
      "description": "LIMS database, DBA {l34}",
      "rules": [
        {{"direction": "ingress", "protocol": "tcp", "port": "1521", "remote_group": "sg-{bl8}-lims-app",
          "description": "from app tier"}},
        {{"direction": "ingress", "protocol": "tcp", "port": "1521", "remote_ip": "10.14.7.88/32",
          "description": "TEMP {f34} laptop, remove after cutover"}}
      ]
    }}
  ]
}}
""", "bl8 p7 u8 d2 l34",
     ["security_groups", "description", "direction", "ingress", "protocol", "remote_ip", "load balancer",
      "bastion"])

case("fw-ru-zayavka-dostup", "firewall", "ru",
     "Russian network access request in prose and a table", "zayavka-setevoy-dostup.txt", """
СЛУЖЕБНАЯ ЗАПИСКА

Кому: начальнику отдела сетевой инфраструктуры {cd1} {cfd1} {cpd1}
От: ведущего инженера {cg5} {cfg5}

Прошу открыть сетевой доступ для проекта миграции:

Источник                    Назначение                   Порт        Срок
10.20.10.50 (сервер обмена) 10.60.1.10 (облако, шлюз)    TCP 443     постоянно
10.60.1.0/24 (облако)       10.20.10.21 (srv-sql-01)     TCP 1433    до 31.03.2027
10.99.0.0/24 (VPN подрядчика) 10.60.1.0/24               TCP 22      до 31.01.2027

Обоснование: перенос базы данных и тестирование обмена с банком. Работы выполняет подрядчик,
{rco3}, инженер {cx}.

Согласовано с отделом информационной безопасности ({cl2}).

14.12.2026                                   {cn5}
""", "cd1 cg5 rco3 rb3 cx cl2 cn5",
     ["СЛУЖЕБНАЯ ЗАПИСКА", "начальнику отдела сетевой инфраструктуры", "ведущего инженера", "Источник",
      "Назначение", "Обоснование", "подрядчик", "информационной безопасности"])

case("fw-de-zonenkonzept", "firewall", "de", "German zone concept, zone names with site names", "zonenkonzept.txt", """
Zonenkonzept Firewall-Cluster FW-{B10}-01/02 (Entwurf v0.3, Verfasser: {i19})

Zone              VLAN   Netz              Beschreibung
Z-{T6}-CLIENT     110    10.31.4.0/22      Arbeitsplätze Verwaltung {t6}
Z-{T6}-SERVER     120    10.31.8.0/24      Server allgemein
Z-{T6}-SCADA      150    10.31.50.0/24     Netzleittechnik, strikt getrennt
Z-{T4}-KW         210    10.32.0.0/22      Kraftwerk {t4}, über Richtfunk
Z-DMZ             300    192.0.2.32/27     Kundenportal, Mail-Gateway
Z-PARTNER         310    172.29.8.0/29     Übergabe an {b13} (MPLS) und Cloud-Gateway
Z-MGMT            999    10.31.250.0/24    Out-of-Band, nur Administratoren

Grundsätze
1. Zwischen SCADA und allen anderen Zonen gilt "alles verboten", Ausnahmen genehmigt Herr {l19} persönlich.
2. Der Zugriff der Partnerzone endet am Übergaberouter. Ansprechpartner beim Provider: Frau {l16}.
3. Regeln ohne Ticketnummer werden beim Review gelöscht.
""", "B10 i19 T6 t6 T4 t4 b13 l19 l16",
     ["Zonenkonzept", "Firewall-Cluster", "Entwurf", "Verfasser", "Arbeitsplätze Verwaltung", "Netzleittechnik",
      "Kraftwerk", "Richtfunk"])

case("fw-en-control-rules", "firewall", "en",
     "control: generic rule base, objects and zones without names", "rulebase-generic.csv", """
Rule,Name,Source Zone,Source,Destination Zone,Destination,Application,Service,Action,Profile,Log
1,Allow-DNS,Trust,Internal-Networks,Untrust,Public-Resolvers,dns,application-default,allow,Strict,end
2,Allow-Web-Browsing,Trust,Internal-Networks,Untrust,any,ssl web-browsing,application-default,allow,Strict,end
3,Allow-Office-Cloud,Trust,Internal-Networks,Untrust,Microsoft-365-Endpoints,ms-office365,application-default,allow,Default,end
4,Allow-Backup-To-Cloud,Server,Backup-Proxies,Untrust,Object-Storage-Endpoints,ssl,tcp-443,allow,Default,end
5,Allow-Patch-Management,Server,Windows-Servers,Server,Update-Server,ms-update,application-default,allow,Default,end
6,Allow-Monitoring,Management,Monitoring-Servers,any,any,snmp ping,application-default,allow,None,start
7,Block-Legacy-Protocols,any,any,any,any,telnet ftp tftp,application-default,deny,None,end
8,Interzone-Default,any,any,any,any,any,any,deny,None,end
""", "",
     ["Source Zone", "Destination Zone", "Application", "Allow-Web-Browsing", "Internal-Networks",
      "Public-Resolvers", "Microsoft-365-Endpoints", "Block-Legacy-Protocols"])

case("fw-ru-nat-table", "firewall", "ru", "Russian NAT and publishing table with owners", "nat-publikatsii.md", """
## Публикации сервисов (NAT), площадка {rt1}

| Внешний адрес | Порт | Внутренний сервер | Порт | Сервис | Владелец | Примечание |
|---|---|---|---|---|---|---|
| 203.0.113.10 | 443 | srv-mail-01 | 443 | веб-почта | {cl5} | сертификат до 14.12.2027 |
| 203.0.113.10 | 25 | srv-mail-01 | 25 | SMTP | {cl5} | только от фильтра провайдера ({rb1}) |
| 203.0.113.11 | 443 | srv-portal-01 | 8443 | портал заказов | {cl1} | WAF включён |
| 203.0.113.12 | 3389 | ПК {cg4} | 3389 | удалённый стол | {cl4} | ЗАКРЫТЬ, заменить на VPN |
| 203.0.113.13 | 1194 | fw-01 | 1194 | OpenVPN | {cl3} | 60 пользователей |

Замечание аудитора ({c2}): публикация RDP наружу недопустима. Срок устранения - 20.12.2026,
ответственный {cl3}, контроль - {cl1}.
""", "rt1 cl5 rb1 cl1 cg4 cl4 cl3 c2",
     ["Публикации сервисов", "Внешний адрес", "Внутренний сервер", "Владелец", "веб-почта", "портал заказов",
      "удалённый стол", "Замечание аудитора"])

case("fw-mixed-change-log", "firewall", "mixed",
     "firewall change log, German and English entries mixed", "fw-changelog.txt", """
Change log fw-{bl6}-{tl4}-cl01 (wird von Hand gepflegt, neueste oben)

2026-12-11 {s28}  Regel 214 neu: Cloud-Gateway -> ERP-DB tcp/30015, Ticket CHG0031177. Freigabe {l15}.
2026-12-09 {s28}  Objekt NET-{T5}-WERK angelegt (10.15.0.0/20), fuer die Standortkopplung
2026-12-04 {s3}   temp rule 213 for discovery appliance, any -> vcenter tcp/443, remove by 2026-12-31
                  (external, {co2})
2026-11-30 {s17}  Regel 87 gelöscht, alter Mailserver. Rücksprache mit Hr. {l19}
2026-11-27 {s28}  firmware 7.2.8 -> 7.2.10, HA failover tested, 2 pings lost
2026-11-20 {s17}  VPN-User {u20} angelegt, Gruppe SSLVPN-Konstruktion
2026-11-12 admin    WARNING: unbekannte Änderung an Regel 12, bitte bei {f28} melden!
""", "bl6 tl4 s28 l15 T5 s3 co2 b2 s17 l19 u20",
     ["Change log", "Regel 214 neu", "Cloud-Gateway", "Standortkopplung", "discovery appliance", "vcenter",
      "firmware", "HA failover"])

case("fw-de-iptables-kommentare", "firewall", "de",
     "iptables rules with German comments naming people", "iptables-regeln.conf", """
# Regelsatz für den Reverse Proxy rp-{bl9}-01
# Stand 08.12.2026, gepflegt von {p40} und {p35}
*filter
:INPUT DROP [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [0:0]
-A INPUT -i lo -j ACCEPT
-A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
# Verwaltung nur aus dem Admin-Netz
-A INPUT -p tcp -s 10.70.250.0/24 --dport 22 -j ACCEPT
# Kundenportal, öffentlich
-A INPUT -p tcp --dport 443 -j ACCEPT
# Ausnahme für das Monitoring des Dienstleisters ({b12}), Wunsch von Frau {l35}
-A INPUT -p tcp -s 198.51.100.210 --dport 5666 -m comment --comment "nrpe {bl12}" -j ACCEPT
# vorübergehend: Lasttest vom Notebook von Herrn {l40}, bis 18.12. wieder entfernen
-A INPUT -p tcp -s 10.70.4.77 --dport 8080 -m comment --comment "lasttest {a40}" -j ACCEPT
-A INPUT -j LOG --log-prefix "INPUT-DROP "
COMMIT
""", "bl9 p40 p35 b12 l35 bl12 l40 a40",
     ["Regelsatz", "Reverse Proxy", "conntrack", "ESTABLISHED,RELATED", "Verwaltung", "Admin-Netz", "Kundenportal",
      "Ausnahme"])

# ---------------------------------------------------------------------------------------------------------------
# network plans
# ---------------------------------------------------------------------------------------------------------------

case("net-de-standortliste", "network", "de",
     "German site list with addresses and WAN links", "standortliste-wan.txt", """
Standorte und WAN-Anbindung, Stand Dezember 2026

Nr  Standort            Adresse                          Nutzer  Anbindung              Provider
1   Zentrale            {st3} 3, 48997 {t6}              420     2x 1 Gbit/s Glasfaser  {b15}
2   Kraftwerk           {st6} 40, 48994 {t4}             60      Richtfunk 200 Mbit/s   Eigenbetrieb
3   Kundenzentrum       {st4} 9, 48997 {t6}              35      VDSL 100 Mbit/s        {b13}
4   Netzleitstelle      {st2} 2a, 48995 {t8}             25      2x 100 Mbit/s MPLS     {b15}
5   Lager und Fuhrpark  Gewerbegebiet Nord, {t11}        12      LTE-Router             {b13}

Kopplung der Standorte: MPLS-VPN "{bl10}-corp" von {b15}, Übergabe in der Zentrale im Raum 0.14.
Internetzugang zentral in {t6}, 500 Mbit/s, redundant über zwei Hauseinführungen.

Geplant: Cloud-Anbindung als weiterer MPLS-Standort (Rechenzentrum {t1}), 1 Gbit/s, Auftrag 88-204417.
Ansprechpartner Netz: {p28}.
""", "st3 t6 b15 st6 t4 st4 b13 st2 t8 t11 bl10 t1 p28",
     ["Standorte", "WAN-Anbindung", "Zentrale", "Kraftwerk", "Glasfaser", "Richtfunk", "Netzleitstelle",
      "Gewerbegebiet Nord"])

case("net-en-vlan-table", "network", "en", "VLAN table per site in markdown", "vlan-plan.md", """
# VLAN plan, {co7}

## Site {t10} (headquarters, 22 {st7})

| VLAN | Name | Subnet | Gateway | DHCP | Purpose |
|---|---|---|---|---|---|
| 10 | MGMT | 10.44.0.0/24 | 10.44.0.1 | no | switches, iLO, PDUs |
| 20 | SRV-PROD | 10.44.8.0/23 | 10.44.8.1 | no | production servers |
| 30 | CLIENTS-{T10} | 10.44.16.0/21 | 10.44.16.1 | yes | office clients |
| 40 | VOICE | 10.44.32.0/23 | 10.44.32.1 | yes | Teams phones |
| 99 | GUEST | 172.20.0.0/22 | 172.20.0.1 | yes | guest Wi-Fi, internet only |

## Site {t2} (warehouse)

| VLAN | Name | Subnet | Gateway | DHCP | Purpose |
|---|---|---|---|---|---|
| 110 | WH-SCANNER | 10.45.0.0/23 | 10.45.0.1 | yes | handheld scanners |
| 120 | WH-WCS-{B1} | 10.45.4.0/24 | 10.45.4.1 | no | warehouse control, vendor {b1} |

Maintained by {p31}. Changes go through the Network Operations queue.
""", "co7 b7 t10 st7 T10 t2 B1 b1 p31",
     ["VLAN plan", "headquarters", "Subnet", "Gateway", "DHCP", "Purpose", "production servers", "guest Wi-Fi"])

case("net-ru-skhema-seti", "network", "ru",
     "Russian network description with sites and providers", "opisanie-seti.txt", """
Описание сети {rco2}

1. Площадки
   - Головной офис: г. {rt1}, ул. {rst}, д. 7. 180 рабочих мест, серверная на 1 этаже.
   - Производство: пос. {rt2}, промзона, корпус 3. 60 рабочих мест, 14 терминалов сбора данных.

2. Каналы связи
   - Интернет в головном офисе: 300 Мбит/с, провайдер {rb1}, резерв - 100 Мбит/с через LTE.
   - Между площадками: L2 VPN 100 Мбит/с от {rb1}, резервный туннель IPsec через интернет.
   - До дата-центра облака: планируется выделенный канал 1 Гбит/с, срок - февраль 2027.

3. Адресация
   - {rt1}: 10.20.0.0/16, серверы 10.20.10.0/24, пользователи 10.20.4.0/23, Wi-Fi 10.20.40.0/22.
   - {rt2}: 10.30.0.0/16.
   - Облако: 10.60.0.0/16 (согласовано с {ci1}).

4. Оборудование ядра: два Cisco Catalyst 9500 в стеке, межсетевой экран FortiGate 200F.

Схему подготовил: {cn3}
""", "rco2 rb2 rt1 rst rt2 rb1 ci1 cn3",
     ["Описание сети", "Площадки", "Головной офис", "Производство", "Каналы связи", "провайдер", "Адресация",
      "Оборудование ядра"])

case("net-de-rackbelegung", "network", "de",
     "German rack and room description with access contacts", "rackbelegung.txt", """
Rackbelegung Serverraum 0.14, Gebäude C, {co10}

Zutritt: Schlüssel und Transponder bei der Haustechnik (Hr. {l34}, Tel. -288). Betreten nur zu zweit.

Rack 1 (Netz)
 HE 42     Patchfeld Glasfaser, Hausübergabe {b15}
 HE 40-41  sw-{bl10}-{tl6}-core01 / core02 (Catalyst 9500)
 HE 38     rt-{bl10}-{tl6}-wan01 (Leihgerät des Providers)
 HE 36-37  fw-{bl10}-01 / 02

Rack 2 (Server)
 HE 20-27  esx-01 bis esx-04 (ProLiant DL380 Gen10)
 HE 10-15  Storage (Shelf 1 bis 3)
 HE 2-5    USV 2x 6 kVA

Rack 3 (SCADA, verschlossen)
 Schlüssel nur bei Herrn {l19} und Frau {l20}.

Klimatisierung: 2 Umluftgeräte, 12 kW. Brandfrüherkennung vorhanden, Löschanlage nicht.
Stromversorgung: zwei Unterverteilungen, eine davon über das Notstromaggregat.
""", "co10 b10 l34 b15 bl10 tl6 l19 l20",
     ["Rackbelegung", "Serverraum", "Zutritt", "Transponder", "Haustechnik", "Patchfeld Glasfaser", "Leihgerät",
      "Klimatisierung"])

case("net-en-wan-links", "network", "en", "WAN link list between named sites with circuit ids", "wan-circuits.csv", """
Circuit ID,A end,Z end,Carrier,Type,Bandwidth,Monthly cost GBP,Contract end,Site contact
{B15}-ETH-004417,{t10} HQ,{t2} Warehouse,{co15},Ethernet private line,1 Gbit/s,2150,2028-03-31,{p31}
{B15}-ETH-004418,{t10} HQ,Colocation {t1},{co15},Ethernet private line,1 Gbit/s,2900,2028-03-31,{p31}
ZT-MPLS-77120,{t10} HQ,{t9} Plant,{co13},MPLS,200 Mbit/s,1480,2027-06-30,{p33}
ZT-MPLS-77121,{t10} HQ,{t4} Sales office,{co13},MPLS,50 Mbit/s,610,2027-06-30,{p24}
INET-0091,{t10} HQ,Internet,{co13},DIA,500 Mbit/s,890,2027-12-31,{p31}
INET-0092,{t2} Warehouse,Internet,local cable provider,Broadband,300 Mbit/s,95,rolling,{p23}
DX-PLANNED,Colocation {t1},Cloud region,cloud provider,Direct Connect,1 Gbit/s,tbd,tbd,{p21}
""", "B15 t10 t2 co15 p31 t1 t9 co13 b13 p33 t4 p24 p23 p21",
     ["Circuit ID", "A end", "Z end", "Ethernet private line", "Bandwidth", "Contract end",
      "Colocation", "Direct Connect"])

case("net-ru-ip-plan", "network", "ru", "Russian IP plan with responsible engineers per segment", "ip-plan.csv", """
Сегмент;VLAN;Подсеть;Шлюз;Площадка;Назначение;Ответственный;Комментарий
SRV;10;10.20.10.0/24;10.20.10.1;{rt1};серверы;{cl3};
USERS-1;20;10.20.4.0/24;10.20.4.1;{rt1};пользователи, этаж 1;{cl3};DHCP
USERS-2;21;10.20.5.0/24;10.20.5.1;{rt1};пользователи, этаж 2;{cl3};DHCP
BUH;25;10.20.6.0/26;10.20.6.1;{rt1};бухгалтерия;{cl3};доступ к банку, просила {cl4}
VOIP;30;10.20.30.0/24;10.20.30.1;{rt1};телефония;{cl5};
WIFI-GUEST;40;10.20.40.0/22;10.20.40.1;{rt1};гостевой Wi-Fi;{cl5};только интернет
PROD;110;10.30.10.0/24;10.30.10.1;{rt2};терминалы цеха;{cl5};
TRANSIT-{B13};900;172.29.8.0/30;172.29.8.1;{rt1};стык с провайдером;{cl1};{rb1}, договор 771/26
CLOUD;-;10.60.0.0/16;-;облако;виртуальная сеть;{cl1};пиринг через VPN
""", "rt1 rt2 cl3 cl4 cl5 cl1 rb1 B13",
     ["Сегмент", "Подсеть", "Шлюз", "Площадка", "Назначение", "Ответственный", "бухгалтерия", "телефония"])

case("net-de-netzplan-beschreibung", "network", "de",
     "German network concept in prose, sites and links", "netzkonzept-auszug.md", """
## 3 Ist-Zustand Netz

Die {co8} betreibt zwei Standorte. Der Hauptsitz liegt in {t7} ({st5} 21), das Auslieferungslager
in {t9}. Beide Standorte sind über eine MPLS-Strecke der {co13} mit 200 Mbit/s verbunden. In {t7}
steht der zentrale Internetübergang mit einem Firewall-Cluster.

Das Labornetz (VLAN 150, 10.60.50.0/24) ist aus Validierungsgründen vom Büronetz getrennt. Messgeräte
sprechen nur mit dem LIMS-Server. Diese Trennung muss in der Cloud erhalten bleiben.

## 4 Soll-Zustand

Die Cloud wird als dritter Standort behandelt. Vorgesehen sind ein IPsec-Tunnel als Sofortlösung und
später eine dedizierte Leitung vom Rechenzentrum {t1} aus. Das Routing erfolgt dynamisch per BGP.
Der Standort {t9} erreicht die Cloud über den Hauptsitz, ein eigener Tunnel ist nicht geplant.

Offene Punkte: Die Adressbereiche hat Herr {l8} vorgeschlagen, die Freigabe durch Frau {l7} steht aus.
""", "co8 b8 t7 st5 t9 co13 b13 t1 l8 l7",
     ["Ist-Zustand", "Hauptsitz", "Auslieferungslager", "MPLS-Strecke", "Internetübergang", "Labornetz",
      "Validierungsgründen", "Messgeräte"])

case("net-en-site-survey", "network", "en",
     "site survey notes of a comms room with local contacts", "site-survey.txt", """
Site survey: {t2} warehouse, comms room and cable routes
Surveyed 8 December 2026 with {p23} (site IT) and the facilities manager, Mr {l11}.

Access
The comms room is on the mezzanine above goods-in. Key from the gatehouse, ask for {f23} or call
extension 4410. No lift, equipment over 30 kg needs the forklift, book with Mr {l11} a day ahead.

Room
One 42U rack, 19 U free. Power is a single 16 A feed, no generator. Cooling is a split unit, 3.5 kW.
Fibre enters from the {b15} chamber in the car park, 12 cores, 4 in use.

Findings
1. The WAN router of {b15} and the firewall share one PDU.
2. The Wi-Fi controller for the scanners is end of support.
3. Cable route to the new WCS cabinet ({b1}) is 94 m, too long for copper, needs fibre.

Next step: quote for a second power feed, owner {l23}.
""", "t2 p23 l11 b15 b1 l23",
     ["Site survey", "comms room", "facilities manager", "mezzanine", "gatehouse", "forklift", "Cooling",
      "Wi-Fi controller"])

case("net-ru-kommutatsiya", "network", "ru",
     "Russian patch journal with port descriptions", "zhurnal-kommutatsii.txt", """
Журнал коммутации, серверная 1, стойка A3

Порт коммутатора   Патч-панель   Подключено                         Описание порта            Кто менял, дата
Te1/0/1            оптика 1-2    srv-esx-01, vmnic4                 ESX01-UPLINK              {cl3}, 02.11
Te1/0/2            оптика 3-4    srv-esx-02, vmnic4                 ESX02-UPLINK              {cl3}, 02.11
Te1/0/14           оптика 9-10   стойка 7, коммутатор доступа       TRUNK-RACK7               {cl5}, 12.12
Gi1/0/24           медь 24       кабинет 214, ПК {cg1}              USER-{L25}                {cl5}, 03.12
Gi1/0/30           медь 30       камера у входа                     CCTV-ENTRANCE             подрядчик, 15.10
Gi1/0/47           медь 47       маршрутизатор провайдера {rb1}     WAN-{B13}                 {cl1}, 20.09
Gi1/0/48           медь 48       резервный канал, LTE-модем         WAN-BACKUP-LTE            {cl1}, 20.09

Замечания: порт Gi1/0/24 без 802.1X по просьбе {cg1}, вернуть после замены ПК.
Журнал ведёт {cn5}.
""", "cl3 cl5 cg1 L25 rb1 B13 cl1 cn5",
     ["Журнал коммутации", "серверная", "Порт коммутатора", "Патч-панель", "Описание порта", "ESX01-UPLINK",
      "коммутатор доступа", "маршрутизатор провайдера"])

case("net-de-control-ip-plan", "network", "de",
     "control: address plan with German segment names only", "adressplan.csv", """
Segment;VLAN;Netz;Maske;Gateway;Verwendung;Zone;DHCP
Verwaltung;110;10.50.4.0;255.255.252.0;10.50.4.1;Arbeitsplätze Verwaltung;Intern;ja
Fertigung;120;10.50.8.0;255.255.254.0;10.50.8.1;Maschinensteuerung und Terminals;Produktion;nein
Lager;130;10.50.10.0;255.255.255.0;10.50.10.1;Handscanner und Etikettendrucker;Produktion;ja
Server;200;10.50.20.0;255.255.255.0;10.50.20.1;Virtualisierung und Datenbanken;Rechenzentrum;nein
Speicher;210;10.50.21.0;255.255.255.0;-;iSCSI, nicht geroutet;Rechenzentrum;nein
Sprache;300;10.50.30.0;255.255.254.0;10.50.30.1;Telefonie;Intern;ja
Gäste;900;172.20.0.0;255.255.252.0;172.20.0.1;Besucher, nur Internet;Extern;ja
Übergabe Cloud;950;172.29.8.0;255.255.255.248;172.29.8.1;Transfernetz zum Cloud-Gateway;Übergang;nein
Verwaltungsnetz Geräte;999;10.50.250.0;255.255.255.0;10.50.250.1;Out-of-Band;Verwaltung;nein
""", "",
     ["Segment", "Verwendung", "Arbeitsplätze Verwaltung", "Maschinensteuerung", "Handscanner", "Virtualisierung",
      "Telefonie", "Besucher"])

case("net-en-bgp-peering-sheet", "network", "en",
     "peering data sheet with NOC contacts of both sides", "peering-datasheet.txt", """
BGP peering data sheet (private interconnect)

                      Customer side                          Provider side
Organisation          {co11}                                 {co15}
AS number             65044 (private)                        64512
Router                rt-{bl11}-{tl10}-edge02                pe3.{tl1}.{d15}
Interface             Te0/0/0/3.3120                         xe-1/2/0.3120
VLAN                  3120                                   3120
IPv4                  172.29.8.2/30                          172.29.8.1/30
MD5 password          exchanged by phone                     exchanged by phone
Prefixes announced    10.44.0.0/16, 10.45.0.0/16             10.60.0.0/16
BFD                   300 ms x 3                             300 ms x 3

Technical contact     {p12}, {u12}@{d11}                     NOC, noc@{d15}
Escalation            {p21}                                  {p16} (service manager)
Maintenance window    Sunday 02:00-05:00                     Tuesday 01:00-04:00

Signed off by {i12} on 10 December 2026.
""", "co11 b11 co15 b15 bl11 tl10 tl1 d15 p12 u12 d11 p21 p16 i12",
     ["BGP peering", "private interconnect", "Customer side", "Provider side", "Organisation", "AS number",
      "Prefixes announced", "Technical contact"])

case("net-ru-vlan-de-ploshchadka", "network", "ru",
     "Russian note on a German site, Latin place and street", "ploshchadka-germaniya.txt", """
Справка по немецкой площадке для отдела сетевой инфраструктуры

Наш новый филиал находится в городе {t3}, адрес: {st1} 14. Здание делим с компанией {co4},
общая серверная на втором этаже. Интернет и каналы связи предоставляет местный оператор {b13}.

Что уже есть:
- стойка 24U, в ней коммутатор Aruba 2930F на 48 портов и маршрутизатор оператора;
- VLAN 10 (управление) 10.70.0.0/24, VLAN 20 (пользователи) 10.70.4.0/23, VLAN 30 (принтеры) 10.70.8.0/24;
- туннель IPsec до головного офиса, 100 Мбит/с.

Контакты на месте: администратор здания {p38} (говорит только по-немецки), от соседей - {p35}.
Заявки на доступ в серверную отправлять на {u38}@{d6} за сутки.

Вопрос к {cd1}: можно ли использовать подсеть 10.70.0.0/16 целиком или она занята?
""", "t3 st1 co4 b4 b13 p38 p35 u38 d6 cd1",
     ["Справка", "филиал", "общая серверная", "местный оператор", "коммутатор Aruba", "маршрутизатор оператора",
      "управление", "туннель IPsec"])

# ---------------------------------------------------------------------------------------------------------------
# statements of work, offers and contracts
# ---------------------------------------------------------------------------------------------------------------

case("sow-de-vertragsparteien", "sow", "de",
     "German contract head, parties with a defined short name", "dienstleistungsvertrag-kopf.txt", """
Dienstleistungsvertrag über Migrations- und Betriebsleistungen

zwischen

{co6}
{st1} 14, 48999 {t4}
vertreten durch den Geschäftsführer {p42}
- nachfolgend "{ac6}" oder "Auftraggeber" genannt -

und

{co5}
{st4} 9, 48997 {t6}
vertreten durch den Vorstand {p11}
- nachfolgend "Auftragnehmer" genannt -

Präambel
Die {ac6} betreibt an den Standorten {t4} und {t5} eine eigene Serverlandschaft und beabsichtigt, diese
bis zum 30.06.2027 in eine Public Cloud zu überführen. Der Auftragnehmer verfügt über die hierfür
erforderliche Erfahrung.

§ 1 Vertragsgegenstand
(1) Der Auftragnehmer erbringt die in Anlage 1 (Leistungsbeschreibung) genannten Leistungen.
(2) Ansprechpartner der {ac6} für alle Fragen dieses Vertrages ist Herr {l15}.
""", "co6 b6 st1 t4 p42 ac6 co5 b5 st4 t6 p11 t5 l15",
     ["Dienstleistungsvertrag", "vertreten durch", "Geschäftsführer", "nachfolgend", "Auftragnehmer", "Vorstand",
      "Präambel", "Serverlandschaft"])

case("sow-de-projektorganisation", "sow", "de",
     "German service description, project roles with names", "anlage1-projektorganisation.md", """
# Anlage 1, Abschnitt 4: Projektorganisation

## 4.1 Rollen

| Rolle | Auftraggeber | Auftragnehmer |
|---|---|---|
| Lenkungsausschuss | Dr. {p42}, {p40} | {p11} |
| Projektleitung | {p15} | {p5} |
| Technische Leitung | {p18} | {p8} |
| Netzwerk | {p28} | {p3} |
| Informationssicherheit | {p41} | nach Bedarf |

## 4.2 Mitwirkungspflichten des Auftraggebers
Der Auftraggeber stellt sicher, dass Herr {l28} oder ein Vertreter an jedem Migrationswochenende
erreichbar ist. Zugänge für die Mitarbeiter des Auftragnehmers beantragt Frau {l18} spätestens zehn
Werktage vor Beginn der jeweiligen Welle.

## 4.3 Eskalation
Stufe 1: Projektleitungen. Stufe 2: Lenkungsausschuss. Stufe 3: Geschäftsführung beider Parteien.

## 4.4 Abnahme
Abnahmeberechtigt sind ausschließlich Herr {l15} und in seiner Abwesenheit Frau {l18}.
""", "p42 p40 p11 p15 p5 p18 p8 p28 p3 p41 l28 l18 l15",
     ["Projektorganisation", "Rollen", "Lenkungsausschuss", "Projektleitung", "Technische Leitung",
      "Informationssicherheit", "Mitwirkungspflichten", "Migrationswochenende"])

case("sow-de-control-leistungsschein", "sow", "de",
     "control: German service schedule without any name", "leistungsschein-betrieb.txt", """
Leistungsschein 3: Betrieb der Plattform

1 Leistungsumfang
Der Auftragnehmer betreibt die virtuellen Maschinen, die Netzwerkkomponenten und die Datensicherung
des Auftraggebers in der Public Cloud. Zum Leistungsumfang gehören Überwachung, Störungsbehebung,
Patchmanagement und die monatliche Berichterstattung.

2 Servicezeiten
Die Hauptbetriebszeit ist Montag bis Freitag von 7 bis 19 Uhr. Außerhalb dieser Zeit gilt die
Rufbereitschaft für Störungen der Priorität 1.

3 Service Level
Verfügbarkeit der Plattform: 99,9 Prozent im Monatsmittel. Reaktionszeit bei Priorität 1: 30 Minuten.
Wiederherstellungszeit bei Priorität 1: 4 Stunden. Die Messung erfolgt am Übergabepunkt.

4 Vergütung
Die Vergütung erfolgt als monatliche Pauschale je verwalteter Instanz. Zusatzleistungen werden nach
Aufwand zum vereinbarten Tagessatz abgerechnet.

5 Laufzeit und Kündigung
Die Mindestlaufzeit beträgt 36 Monate. Die Kündigungsfrist beträgt sechs Monate zum Laufzeitende.
""", "",
     ["Leistungsschein", "Leistungsumfang", "Datensicherung", "Patchmanagement", "Hauptbetriebszeit",
      "Rufbereitschaft", "Verfügbarkeit", "Vergütung"])

case("sow-de-avv-unterauftragnehmer", "sow", "de",
     "German data processing agreement, subcontractor list", "avv-anlage-unterauftragnehmer.txt", """
Vereinbarung zur Auftragsverarbeitung, Anlage 3: Unterauftragnehmer und Kontakte

Verantwortlicher: {co9}, {st2} 2a, 48995 {t8}
Auftragsverarbeiter: {co12}

1 Genehmigte Unterauftragnehmer
Nr  Unternehmen                 Sitz           Leistung
1   {co4}                       {t1}           Betrieb der Rechenzentrumsflächen
2   {co1}                       {t10}          Support der Lagersoftware, Fernzugriff
3   {co15}                      {t6}           Datenleitungen

2 Ansprechpartner
Datenschutzbeauftragte des Verantwortlichen: {p44}, datenschutz@{d9}
Informationssicherheitsbeauftragter des Auftragsverarbeiters: {p19}
Weisungsberechtigt beim Verantwortlichen: Herr {l40}, Frau {l41}
Weisungsempfänger beim Auftragsverarbeiter: Herr {l19}

3 Meldung von Datenschutzverletzungen
Unverzüglich, spätestens binnen 24 Stunden, per E-Mail an Frau {l44} und telefonisch an die Leitstelle.
""", "co9 b9 st2 t8 co12 b12 co4 t1 co1 t10 co15 t6 p44 d9 p19 l40 l41 l19 l44",
     ["Auftragsverarbeitung", "Unterauftragnehmer", "Verantwortlicher", "Auftragsverarbeiter", "Unternehmen",
      "Rechenzentrumsflächen", "Datenschutzbeauftragte", "Weisungsberechtigt"])

case("sow-en-statement-of-work", "sow", "en",
     "English SOW head with defined terms for both parties", "sow-004-migration.txt", """
STATEMENT OF WORK No. 4
under the Master Services Agreement dated 1 March 2025

between {co11}, a company registered in England and Wales, whose registered office is at
9 {st7}, {t10} ("{ac11}" or the "Customer")
and {co3}, {st6} 40, 48994 {t4}, Germany (the "Supplier").

1. Scope
The Supplier will migrate the workloads listed in Schedule A from the Customer's data centre in
{t10} to the cloud landing zone built under Statement of Work No. 3.

2. Key personnel
For {ac11}: {p21} (Programme Sponsor), {p23} (Technical Authority).
For the Supplier: {p6} (Engagement Manager), {p8} (Lead Architect).
Neither party will replace key personnel without 20 Business Days' notice.

3. Charges
Fixed price of GBP 184,000, invoiced against the milestones in Schedule B.

4. Acceptance
Deliverables are accepted when {ac11}'s Technical Authority signs the acceptance certificate.
""", "co11 b11 st7 t10 ac11 co3 b3 st6 t4 p21 p23 p6 p8",
     ["STATEMENT OF WORK", "Master Services Agreement", "registered office", "Customer", "Supplier", "Schedule A",
      "Programme Sponsor", "Technical Authority"])

case("sow-en-signature-notices", "sow", "en",
     "notices clause and signature block of an English contract", "msa-notices-signatures.txt", """
18. Notices

18.1 Notices under this Agreement must be in writing and sent to:

Customer: {co7}, Attn. General Counsel, 22 {st7}, {t10}; copy by email to legal@{d7}
Supplier: {co2}, Attn. {p5}, {st3} 3, 48997 {t6}, Germany; copy by email to {u5}@{d2}

18.2 A notice sent by email is deemed received on the next Business Day.

IN WITNESS WHEREOF the parties have executed this Agreement on the date first written above.

Signed for and on behalf of                  Signed for and on behalf of
{co7}                                        {co2}

Name:  {p43}                                 Name:  {p11}
Title: Chief Information Officer             Title: Managing Director
Date:  11 December 2026                      Date:  14 December 2026

Witness: {i22}                               Witness: {i3}
""", "co7 b7 st7 t10 d7 co2 b2 p5 st3 t6 u5 d2 p43 p11 i22 i3",
     ["Notices", "Agreement", "General Counsel", "Business Day", "IN WITNESS WHEREOF", "Signed for and on behalf of",
      "Chief Information Officer", "Managing Director"])

case("sow-ru-dogovor-preambula", "sow", "ru",
     "Russian contract preamble, names in the genitive", "dogovor-okazaniya-uslug.txt", """
ДОГОВОР № 771/26
возмездного оказания услуг

г. {rt1}                                                                 «14» декабря 2026 г.

{rco2}, именуемое в дальнейшем «Заказчик», в лице генерального директора
{cg1} {cfg1} {cpg1}, действующего на основании Устава, с одной стороны, и
{rco3}, именуемое в дальнейшем «Исполнитель», в лице директора
{cg5} {cfg5} {cpg5}, действующего на основании Устава, с другой стороны,
совместно именуемые «Стороны», заключили настоящий Договор о нижеследующем.

1. ПРЕДМЕТ ДОГОВОРА
1.1. Исполнитель обязуется оказать услуги по переносу информационных систем Заказчика в облачную
инфраструктуру, а Заказчик обязуется принять и оплатить эти услуги.
1.2. Перечень систем и сроки приведены в Техническом задании (Приложение № 1).

2. СТОИМОСТЬ И ПОРЯДОК РАСЧЁТОВ
2.1. Стоимость услуг составляет 4 800 000 рублей, НДС не облагается.
2.2. Оплата производится поэтапно в течение 10 банковских дней после подписания акта.
""", "rt1 rco2 rb2 cg1 rco3 rb3 cg5",
     ["ДОГОВОР", "возмездного оказания услуг", "Заказчик", "Исполнитель", "генерального директора",
      "действующего на основании Устава", "ПРЕДМЕТ ДОГОВОРА", "Техническом задании"])

case("sow-ru-akt-ip", "sow", "ru", "Russian acceptance act with a sole proprietor", "akt-vypolnennykh-rabot.txt", """
АКТ № 12
сдачи-приёмки выполненных работ к договору № Д-31/2023

г. {rt1}                                                    30 ноября 2026 г.

Индивидуальный предприниматель {cl5} {cf5} {cp5} (ИП {cn5}), именуемый в дальнейшем
«Подрядчик», и {rco1}, именуемое в дальнейшем «Заказчик», в лице технического директора
{cg3} {cfg3} {cpg3}, составили настоящий акт о том, что Подрядчик выполнил, а Заказчик принял
следующие работы:

1. Настройка резервного копирования виртуальных машин (20 шт.)              120 000 руб.
2. Обновление прошивки системы хранения данных                              45 000 руб.
3. Аудит учётных записей в службе каталогов                                 30 000 руб.

Итого: 195 000 (сто девяносто пять тысяч) рублей, без НДС.
Работы выполнены в полном объёме и в срок. Заказчик претензий не имеет.

Подрядчик: ______________ / {cn5}        Заказчик: ______________ / {cn3}
""", "rt1 cl5 cn5 rco1 rb1 cg3 cn3",
     ["АКТ", "сдачи-приёмки выполненных работ", "Индивидуальный предприниматель", "Подрядчик", "Заказчик",
      "технического директора", "резервного копирования", "службе каталогов"])

case("sow-ru-tekhzadanie", "sow", "ru",
     "Russian terms of reference, responsible persons per stage", "tekhnicheskoe-zadanie.md", """
# Приложение № 1. Техническое задание

## 1. Общие сведения
Заказчик: {rco2}. Исполнитель: {rco3}. Площадки Заказчика: {rt1} (головной офис) и {rt2}.

## 2. Этапы работ

| Этап | Содержание | Срок | Ответственный от Заказчика | Ответственный от Исполнителя |
|---|---|---|---|---|
| 1 | Обследование и инвентаризация | 20.12.2026 | {cn3} | {cx} |
| 2 | Проект целевой архитектуры | 25.01.2027 | {cn1} | {cn5} |
| 3 | Перенос тестовых систем | 20.02.2027 | {cn3} | {cx} |
| 4 | Перенос 1С и СУБД | 20.03.2027 | {cn4} | {cn5} |
| 5 | Опытная эксплуатация | 20.04.2027 | {cn1} | {cn5} |

## 3. Требования
3.1. Простой системы 1С при переносе - не более 8 часов, в выходные дни.
3.2. Все работы на площадке в {rt2} согласуются с {ci1} не позднее чем за три дня.
3.3. Данные бухгалтерии не покидают территорию страны. Контроль - {cl4} {cf4} {cp4}.
""", "rco2 rb2 rco3 rb3 rt1 rt2 cn3 cx cn1 cn5 cn4 ci1 cl4",
     ["Техническое задание", "Общие сведения", "Этапы работ", "Ответственный от Заказчика",
      "Обследование и инвентаризация", "целевой архитектуры", "Опытная эксплуатация", "Требования"])

case("sow-ru-kommercheskoe-predlozhenie", "sow", "ru",
     "Russian offer letter with addressee in the dative", "kommercheskoe-predlozhenie.txt", """
Исх. № 418 от 11.12.2026

Генеральному директору
{rco2}
{cd1} {cfd1} {cpd1}

КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ

Уважаемый {cfp1}!

В ответ на запрос Вашего сотрудника, {cg4} {cfg4} {cpg4}, направляем расчёт стоимости аренды
облачной инфраструктуры.

Состав: 12 виртуальных машин (96 vCPU, 512 ГБ ОЗУ), 8 ТБ хранилища на SSD, резервное копирование
с глубиной 30 дней, выделенный канал 1 Гбит/с до площадки в {rtp1}.

Стоимость: 412 000 рублей в месяц без НДС при сроке договора 36 месяцев.
Предложение действительно до 31.01.2027.

Технические вопросы можно задать нашему архитектору, {cd5} {cfd5} ({ct5}@{d12}).

С уважением,
коммерческий директор {rco3}
{cf6} {cl6}
""", "rco2 rb2 cd1 cfp1 cg4 rt1 cd5 ct5 d12 rco3 rb3 cl6",
     ["Генеральному директору", "КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ", "Уважаемый", "облачной инфраструктуры",
      "виртуальных машин", "хранилища", "выделенный канал", "коммерческий директор"])

case("sow-ru-dopsoglashenie-rekvizity", "sow", "ru",
     "Russian addendum with requisites and signatories", "dopolnitelnoe-soglashenie.txt", """
ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ № 2
к договору № 771/26 от 14.12.2026

Стороны договорились:
1. Продлить срок оказания услуг по этапу 3 до 15.03.2027 в связи с задержкой поставки канала связи.
2. Назначить ответственным за приёмку со стороны Заказчика {cg3} {cfg3} {cpg3} вместо {cg1}.
3. Остальные условия договора остаются без изменений.

РЕКВИЗИТЫ И ПОДПИСИ СТОРОН

Заказчик                                   Исполнитель
{rco2}                                     {rco3}
г. {rt1}, ул. {rst}, д. 7                  пос. {rt2}, промзона, корпус 3, офис 12
ИНН 9900112233, КПП 990001001              ИНН 9900445566, КПП 990002001
р/с 40702810000000009901                   р/с 40702810000000009902
Генеральный директор                       Директор

____________ {cn1}                         ____________ {cn5}
М.П.                                       М.П.
""", "cg3 cg1 rco2 rb2 rco3 rb3 rt1 rst rt2 cn1 cn5",
     ["ДОПОЛНИТЕЛЬНОЕ СОГЛАШЕНИЕ", "Стороны договорились", "ответственным за приёмку", "РЕКВИЗИТЫ И ПОДПИСИ СТОРОН",
      "Заказчик", "Исполнитель", "ИНН", "Генеральный директор"])

case("sow-ru-nda", "sow", "ru",
     "Russian confidentiality agreement naming authorised persons", "soglashenie-o-konfidentsialnosti.txt", """
СОГЛАШЕНИЕ О КОНФИДЕНЦИАЛЬНОСТИ

{rco1} (далее - «Раскрывающая сторона») и {co12}, Германия, {t7}, {st5} 21
(далее - «Получающая сторона»), заключили настоящее Соглашение.

1. Конфиденциальной признаётся любая информация о сетевой инфраструктуре, схемах адресации, учётных
записях и средствах защиты Раскрывающей стороны, переданная в ходе обследования.

2. Доступ к информации со стороны Получающей стороны имеют только следующие лица:
   - {p19}, руководитель проекта;
   - {p25}, инженер;
   - {p27}, инженер.

3. Передача информации производится через {cg2} {cfg2} {cpg2} (отдел информационной безопасности)
   по защищённому каналу. Копирование на личные устройства запрещено.

4. Срок действия Соглашения - три года с даты подписания.

От Раскрывающей стороны: {cn6}             От Получающей стороны: {i19}
""", "rco1 rb1 co12 b12 t7 st5 p19 p25 p27 cg2 cn6 i19",
     ["СОГЛАШЕНИЕ О КОНФИДЕНЦИАЛЬНОСТИ", "Раскрывающая сторона", "Получающая сторона", "сетевой инфраструктуре",
      "схемах адресации", "руководитель проекта", "инженер", "защищённому каналу"])

case("sow-ru-sla-prilozhenie", "sow", "ru", "Russian SLA annex with escalation contacts", "prilozhenie-sla.md", """
# Приложение № 3. Уровень обслуживания (SLA)

## 1. Показатели
- Доступность виртуальной инфраструктуры: 99,9 % в месяц.
- Время реакции на инцидент первого приоритета: 15 минут.
- Время восстановления при инциденте первого приоритета: 4 часа.

## 2. Порядок обращения
Обращения принимаются круглосуточно по телефону +7 (555) 010-45-00 и по адресу support@{d12}.

## 3. Эскалация

| Уровень | Исполнитель | Заказчик | Срок |
|---|---|---|---|
| 1 | дежурный инженер | дежурный администратор | сразу |
| 2 | {c5}, руководитель службы поддержки | {c3}, начальник отдела ИТ | через 1 час |
| 3 | {c6}, коммерческий директор | {c1}, генеральный директор | через 4 часа |

## 4. Отчётность
Ежемесячный отчёт направляется {cd3} до 5-го числа. Спорные случаи разбирают {cl5} и {cl3}
на ежеквартальной встрече.
""", "d12 c5 c3 c6 c1 cl5 cl3",
     ["Уровень обслуживания", "Показатели", "Доступность", "Время реакции", "Порядок обращения", "Эскалация",
      "дежурный инженер", "Отчётность"])

case("sow-ru-zayavka-tender", "sow", "ru", "Russian tender application with a team list", "zayavka-na-uchastie.txt", """
ЗАЯВКА НА УЧАСТИЕ В ЗАКУПКЕ
Предмет закупки: услуги по миграции серверной инфраструктуры в облако

Участник: {rco3}
Юридический адрес: пос. {rt2}, промзона, корпус 3, офис 12
Контактное лицо: {cf6} {cp6} {cl6}, тел. +7 (555) 010-45-10

Опыт выполнения аналогичных работ
1. {rco1}, 2025 год: перенос 60 серверов, отзыв подписал технический директор {cn3}.
2. {co6} (Германия), 2026 год: перенос почтовой системы на 1 400 ящиков совместно с {co5}.

Состав проектной команды
Руководитель проекта - {c5}, сертификат PMP.
Архитектор - {cx}, 12 лет опыта.
Сетевой инженер - {p25}, сертификат CCNP.

Цена предложения: 4 650 000 рублей без НДС. Срок выполнения: 120 календарных дней.

Директор ______________ {cn5}
""", "rco3 rb3 rt2 cl6 rco1 rb1 cn3 co6 b6 co5 b5 c5 cx p25 cn5",
     ["ЗАЯВКА НА УЧАСТИЕ В ЗАКУПКЕ", "Предмет закупки", "Участник", "Юридический адрес", "Контактное лицо",
      "технический директор", "Состав проектной команды", "Архитектор"])

case("sow-mixed-change-request", "sow", "mixed",
     "contract change request, German with English terms", "change-request-cr07.txt", """
Change Request CR-07 zum Statement of Work Nr. 4

Antragsteller: {p15} ({ac6})
Empfänger: {p5}, Engagement Manager, {co2}

Beschreibung der Änderung
Die Welle 3 (ERP) wird um vier Wochen verschoben. Grund: Der Jahresabschluss der {ac6} lässt im
Januar kein Downtime-Fenster zu. Zusätzlich wünscht der Auftraggeber einen zweiten Dry Run.

Auswirkungen
- Timeline: Go-live neu am 13.03.2027 statt 13.02.2027.
- Aufwand: plus 6 Personentage Lead Architect ({l8}), plus 4 Personentage Projektleitung.
- Kosten: 11.400 EUR netto nach Rate Card.

Bewertung des Auftragnehmers
Machbar, sofern die Hypercare-Phase nicht in die Osterferien fällt. Herr {l3} ist vom 29.03. bis 09.04.
nicht verfügbar.

Freigabe
Auftraggeber: ____________ ({l15})     Auftragnehmer: ____________ ({l5})
""", "p15 ac6 p5 co2 b2 l8 l3 l15 l5",
     ["Change Request", "Statement of Work", "Antragsteller", "Engagement Manager", "Jahresabschluss",
      "Downtime-Fenster", "Dry Run", "Lead Architect"])

# ---------------------------------------------------------------------------------------------------------------
# hard but fair
# ---------------------------------------------------------------------------------------------------------------

case("hard-de-all-caps", "hard", "de", "names in capitals in a badge list and a headline", "zutrittsliste.txt", """
ZUTRITTSLISTE RECHENZENTRUM {T1} - GÜLTIG AB 01.01.2027

FIRMA: {B6}          AUSWEIS   BEREICH
{P15}                 A-1041    HALLE 2, KÄFIG 14
{P18}                 A-1042    HALLE 2, KÄFIG 14
{L17}, {f17}          A-1043    HALLE 2, KÄFIG 14, MEET-ME-ROOM

FIRMA: {B5} (DIENSTLEISTER)
{P10}                 B-2210    HALLE 2, KÄFIG 14 (NUR IN BEGLEITUNG)

GESPERRT SEIT 30.11.2026
{P20}                 A-0977    AUSGESCHIEDEN

HINWEISE
JEDER ZUTRITT IST 24 STUNDEN VORHER ANZUMELDEN. BESUCHER OHNE AUSWEIS WERDEN VOM WACHDIENST
ABGEWIESEN. WERKZEUG UND DATENTRÄGER SIND AN DER SCHLEUSE ANZUGEBEN.

Änderungen der Liste nur schriftlich durch den Kunden an die Leitstelle.
""", "T1 B6 P15 P18 L17 B5 P10 P20",
     ["ZUTRITTSLISTE", "RECHENZENTRUM", "AUSWEIS", "BEREICH", "HALLE 2", "MEET-ME-ROOM", "DIENSTLEISTER",
      "WACHDIENST"])

case("hard-en-lower-case-dictation", "hard", "en", "dictated note, every name in lower case", "voice-note.txt", """
ok quick voice note after the call with the customer so i do not forget

the main contact is {lo21} he runs the platform team at {bl7}. his boss is a lady called
{lo43} she signs the budget. the network guy is {lo31} and he was pretty sceptical about
moving the firewalls

they have two data centres one in {tl10} and a small one in {tl2} which they want to close first.
about three hundred virtual machines mostly windows some red hat and one old solaris box that
{a23} looks after and nobody else understands

next steps i send the rvtools template to {f21} tomorrow and {a31} sends the wan diagram.
the workshop is in the second week of january at their office in {tl10}

oh and their current provider is {bl15} contract ends in march
""", "lo21 bl7 lo43 lo31 tl10 tl2 a23 a31 bl15",
     ["voice note", "main contact", "platform team", "budget", "firewalls", "data centres", "virtual machines",
      "red hat"])

case("hard-de-reversed-initials-genitive", "hard", "de",
     "surname first, initials and German genitive forms", "uebergabenotiz.txt", """
Übergabenotiz Projekt Arbeitsplatz, Stand 14.12.

Zuständig bleibt {r36}. Vertretung über die Feiertage: {r39}.

Was läuft:
- {l36}s Team rollt die neuen Notebooks im Vertrieb aus, 25 von 60 sind fertig.
- Die Paketierung hängt an {l34}' Freigabe für den VPN-Client (er ist erst am 04.01. zurück).
- {i38} hat das Autopilot-Profil angepasst, Test steht aus.
- Laut {i37} gibt es noch keine Zustimmung des Betriebsrats für die Standortdaten.

Was offen ist:
- {l38}s Skript für die Treiber läuft auf den Geräten in Halle 2 nicht, Ursache unklar.
- Die Liste der Sonderfälle liegt auf {l37}s Laufwerk, bitte in den Projektordner kopieren.

Bei Rückfragen zuerst Herrn {l39} fragen, nicht mich.
""", "r36 r39 l36 l34 i38 i37 l38 l37 l39",
     ["Übergabenotiz", "Zuständig", "Vertretung", "Feiertage", "Notebooks", "Paketierung", "Autopilot-Profil",
      "Zustimmung des Betriebsrats"])

case("hard-en-possessive-compounds", "hard", "en",
     "possessives, hyphen compounds and names after technical terms", "ops-notes.txt", """
Ops notes, week 50

- {l21}'s laptop still has the old VPN profile, he cannot reach the bastion. Reimage on Monday.
- The {l23}-cluster (yes, we still call it that) is the last vSphere 6.7 island. Four hosts, 31 VMs.
- Jenkins {l25} set up in 2019 runs under his own account. Nobody has the password since he left.
- Ask the {b1} people why their agent needs local admin. Their engineer {f2} promised an answer.
- Backup of NAS {t2} failed twice. The {t2}-NAS is full, {l22}'s team must delete old scans.
- DNS: the zone {bl7}-legacy.local is still referenced by 14 servers. Owner per CMDB: {i31}.
- New naming rule from {l43}: no more servers named after people. Rename {a24}-test-01 by January.
""", "l21 l23 l25 b1 t2 l22 bl7 i31 l43 a24",
     ["Ops notes", "VPN profile", "bastion", "Reimage", "vSphere 6.7", "Jenkins", "local admin", "NAS"])

case("hard-mixed-paths-urls-display-names", "hard", "mixed",
     "names in file paths, URLs and quoted display names", "fundstellen.txt", r"""
Fundstellen aus dem Assessment (zur Bereinigung vor der Migration)

1. Skripte mit festen Pfaden
   C:\Users\{s17}\Desktop\robocopy_neu.cmd
   C:\Users\{u18}\Documents\Passwoerter.xlsx   <- sofort entfernen!
   \\fs-{bl6}-01\home$\{s20}\CAD\Lizenz.lic
   /home/{s28}/bin/backup-fw.sh

2. Links in der Dokumentation
   https://wiki.{d6}/display/~{s15}/Notfallhandbuch
   https://git.{d6}/{u17}/ad-tools/-/blob/main/README.md
   https://{bl6}.sharepoint.example/personal/{a18}_{bl6}_example/Documents/Netzplan.vsdx

3. Absender in Systemmails
   From: "{r15}" <{u15}@{d6}>
   From: "{f18} {l18} (IT)" <it-betrieb@{d6}>
   Reply-To: '{l28}, {f28}' <{s28}@{d6}>

4. Geplante Tasks
   Task "Export_{a20}" läuft als {B6}\{s20}, letzter Lauf 0x1
""", "s17 u18 bl6 s20 s28 d6 s15 u17 a18 r15 u15 l18 l28 a20 B6",
     ["Fundstellen", "Assessment", "Bereinigung", "Skripte", "Desktop", "Documents", "Notfallhandbuch",
      "Dokumentation"])

case("hard-ru-declensions", "hard", "ru",
     "Russian surnames in every case, also plural and lower case", "zametki-rukovoditelya.txt", """
Заметки к совещанию

1. {cl1} опять не прислал отчёт. Поговорить с {ci1} лично, без {cg1} проект не закрыть.
2. О {cl5}е: хороший инженер, но перегружен. Часть задач {cg5} передать {cd3}.
3. У {cg6} заканчивается срок сертификата по безопасности, оплатить продление.
4. {cl4} просит новый ноутбук. У {cg4} действительно старый, согласовать.
5. Подрядчики. С {rb3}ом работаем дальше, от услуг {rb1}а по интернету отказываемся с марта.
6. Немцы: письмо от {scf3} {scl3} так и лежит без ответа. Ответить ей на этой неделе.
7. Отпуска: {cl3} с 28 декабря, {cl2} с 11 января. За {cl3} остаётся {cl5}.

Не забыть: поздравить {cfp2} с юбилеем 19-го.
""", "cl1 ci1 cg1 cl5 cg5 cg6 cl4 cg4 rb3 rb1 scl3 cl3 cl2 cfp2",
     ["Заметки к совещанию", "отчёт", "проект", "хороший инженер", "сертификата по безопасности", "ноутбук",
      "Подрядчики", "интернету"])

case("hard-de-line-break-split", "hard", "de",
     "hard wrapped German mail, names split over two lines", "umbruch-mail.txt", """
> Sehr geehrte Damen und Herren,
>
> wie in der Besprechung vom Dienstag vereinbart, übernimmt ab Januar Herr {f17}
> {l17} die technische Leitung auf unserer Seite. Seine Stellvertreterin ist Frau {f20}
> {l20}. Bitte richten Sie alle Anfragen zu Firewall-Freischaltungen künftig an die {b6}
> Maschinenbau GmbH, Abteilung IT-Betrieb, und nicht mehr an einzelne Personen.
>
> Für den Standort {t5} bleibt es bei der bisherigen Regelung: Ansprechpartner vor Ort ist Herr
> {l38}, erreichbar über die Zentrale. Der Zugang zum Serverraum erfolgt nur in Begleitung von
> Herrn {l38} oder von Frau
> {l37}.
>
> Die Zugangsdaten für das Monitoring sendet Ihnen Herr Dr. {k42} in einer getrennten,
> verschlüsselten Nachricht.
>
> Mit freundlichen Grüßen
> i. V. {f15}
> {l15}
""", "l17 l20 b6 t5 l38 l37 k42 l15",
     ["Sehr geehrte Damen und Herren", "Besprechung", "technische Leitung", "Stellvertreterin",
      "Firewall-Freischaltungen", "Abteilung IT-Betrieb", "Serverraum", "Monitoring"])

case("hard-ru-caps-and-translit", "hard", "ru",
     "Russian order with surnames in capitals and Latin logins", "prikaz-o-dostupe.txt", """
ПРИКАЗ № 214-ИТ
о предоставлении административного доступа

В связи с началом работ по миграции ПРИКАЗЫВАЮ:

1. Предоставить права администратора домена следующим сотрудникам:
   {CL3} С. Н. (учётная запись adm-{ct3})
   {CL5} А. Б. (учётная запись adm-{ct5})

2. Предоставить временный доступ к серверам тестового контура сотрудникам подрядчика:
   {CL1} Д. А., логин ext-{ct1}, до 31.03.2027.

3. Контроль за исполнением возложить на начальника отдела информационной безопасности
   {CL2} О. В.

4. Домашние каталоги /home/{ct3} и /home/{ct5} перенести на новый файловый сервер до 25.12.2026.

Генеральный директор                                   {cn1}

С приказом ознакомлены: {cl3}, {cl5}, {cl2}
""", "CL3 ct3 CL5 ct5 CL1 ct1 CL2 cn1 cl3 cl5 cl2",
     ["ПРИКАЗ", "о предоставлении административного доступа", "ПРИКАЗЫВАЮ", "администратора домена",
      "учётная запись", "тестового контура", "Домашние каталоги", "файловый сервер"])

case("hard-de-short-names-compounds", "hard", "de",
     "short surnames, compounds and names next to product names", "betriebsnotizen.txt", """
Betriebsnotizen KW 50, Team Server

Mo: Der {l34}-Server (alter Lizenzserver von Herrn {l34}) ist abgeschaltet. Niemand hat sich gemeldet.
Di: Exchange {l2} sagt, die DAG ist wieder gesund. Frau {l2} hat die Datenbankkopien neu gesetzt.
Mi: Citrix {l39} ist krank, die Golden Images macht diese Woche niemand.
    Das {l17}-Skript zum Aufräumen der Profile läuft jetzt als geplanter Task.
Do: Veeam Job "{l35} Test" gelöscht, war ein Überbleibsel. Frau {l35} wusste nichts mehr davon.
    Oracle-Lizenz: {l40} will die Zahlen bis Montag, {l41} prüft die Verträge.
Fr: Übergabe an die Rufbereitschaft. SAP Basis {k43} hat das Bereitschaftshandy.

Merker: Im Wiki steht noch überall "{l14} fragen". Herr {l14} ist seit 2024 im Ruhestand.
""", "l34 l2 l39 l17 l35 l40 l41 k43 l14",
     ["Betriebsnotizen", "Team Server", "Lizenzserver", "Exchange", "Datenbankkopien", "Citrix", "Golden Images",
      "Veeam Job"])

case("hard-ru-lower-case-dictation", "hard", "ru",
     "dictated Russian note, names in lower case", "golosovaya-zametka.txt", """
так записываю по итогам встречи пока не забыл

у заказчика главный по айти {cflo1} {clo1} он принимает все решения. его заместитель {clo3}
отвечает за сеть и против переезда файлового сервера. бухгалтерию представляла {cflo4}
фамилию не запомнил кажется {clo4}

компания называется {rblo2} у них два офиса один в городе {rtlo1} второй где то в области.
серверов около девяноста половина виртуальные. интернет у них от {rblo1}а договор до лета

что обещал прислать шаблон для инвентаризации {clo3} заполнит до пятницы. расчёт стоимости
для {cglo1} к двадцатому числу

и ещё у них работает подрядчик {clo5} он ип обслуживает один эс и резервные копии
с ним надо поговорить отдельно
""", "clo1 clo3 clo4 rblo2 rtlo1 rblo1 cglo1 clo5",
     ["по итогам встречи", "главный по айти", "заместитель", "файлового сервера", "бухгалтерию",
      "шаблон для инвентаризации", "расчёт стоимости", "резервные копии"])

case("hard-ru-paths-and-quotes", "hard", "ru",
     "Russian audit findings, names in paths, mails and after terms", "zamechaniya-audita.txt", r"""
Замечания по результатам аудита файлового сервера

1. Личные папки в общем разделе:
   D:\Obmen\{cl1}\договоры 2024
   D:\Obmen\{cl4}_бухгалтерия\банк
   D:\Obmen\{ct5}\distr\1c_backup.dt (48 ГБ)

2. Учётные записи без владельца: {ct1}_old, test_{ct3}, admin2.

3. Правила пересылки почты наружу:
   "{cl6} {cf6}" <{ct6}@{d10}> -> личный ящик на публичном сервисе
   «{cn2}» <{ct2}@{d10}> -> {ct2}@{d12}

4. Сервер SQL {cl3} настраивал сам, пароль sa знает только он. То же с маршрутизатором Mikrotik {cg5}.

5. В скрипте резервного копирования жёстко прописан путь \\nas-{ct1}\backup и адрес для отчётов {ct1}@{d10}.

Рекомендация: перенести личные папки в домашние каталоги, учётные записи из п. 2 отключить.
""", "cl1 cl4 ct5 ct1 ct3 cl6 ct6 d10 cn2 ct2 d12 cl3 cg5",
     ["Замечания по результатам аудита", "Личные папки", "договоры 2024", "Учётные записи без владельца",
      "Правила пересылки почты", "Сервер SQL", "маршрутизатором Mikrotik", "Рекомендация"])
