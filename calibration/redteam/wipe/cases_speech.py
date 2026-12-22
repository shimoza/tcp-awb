"""Red team of wipe mode, case module speech (fix 6 of the UX review of 2026-12-18): the shapes a speech to text gives
a name, written the way an attacker of the name finder would. A recording without capitals and without marks, a
recording without capitals that kept its marks, a speaker label in every form a tool writes (in capitals, in lower
case, in brackets, after an arrow, with a role, in a subtitle block, in a JSON export), a name after a greeting or
after a role, a name the tool split, glued or spelled out, a hyphenated surname, and the Russian cases of German names
in Cyrillic and in Latin letters. German, English, Russian and mixed. The cases at the end name nobody: greetings,
roles, neutral labels and technical words that must stay.

Not one of the nine dimensions of harness.DIMENSIONS (their count is fixed by tests/test_redteam_pack.py): `awb clean
measure` and the gate of `awb wipe-learn` read every cases_*.py of this folder, this one too. Every name comes from
tests/fixtures.py, written here by reference; hosts end in .example. Nothing here is real.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tests import fixtures as fx  # noqa: E402

N = {}
for i, key in enumerate("JAMLSHKFVR"):
    N[key] = fx.MEETING_FIRSTS[i]                  # J Jonas, A Anna, M Markus ... the first names of the fixtures
    N[key + "L"] = fx.MEETING_LASTS[i]             # JL the surname of the same person
    N[key.lower()] = fx.MEETING_FIRSTS[i].lower()  # j the first name in lower case
    N[key.lower() + "l"] = fx.MEETING_LASTS[i].lower()
    N[key + "U"] = fx.MEETING_FIRSTS[i].upper()
    N[key + "LU"] = fx.MEETING_LASTS[i].upper()
N["U1"], N["U2"] = fx.UNLISTED_FIRSTS
N["u1"], N["u2"] = (u.lower() for u in fx.UNLISTED_FIRSTS)
for key, brand in zip(("OX", "PZ", "TD", "GB"), fx.MEETING_BRANDS):
    N[key], N[key.lower()] = brand, brand.lower()
N["P1"], N["P2"] = fx.MEETING_PLACES
N["p1"], N["p2"] = (p.lower() for p in fx.MEETING_PLACES)
# the same people as a Russian speaker writes them: RJ the first name, RJL the surname, rj and rjl in lower case
for key, first, last in zip("JMSH", fx.SPEECH_CYRILLIC_FIRSTS, fx.SPEECH_CYRILLIC_LASTS):
    N["R" + key], N["R" + key + "L"] = first, last
    N["r" + key.lower()], N["r" + key.lower() + "l"] = first.lower(), last.lower()
N["RML_"], N["rml_"] = N["RML"][:-1], N["rml"][:-1]          # the stem of a surname on a soft sign (Квиддел-я, -ем)
N["RS_"], N["rs_"] = N["RS"][:-1], N["rs"][:-1]              # the stem of a first name on -а (Сабин-ы, -ой)
N["RUS"], N["rus"] = fx.SPEECH_RUSSIAN_SURNAME, fx.SPEECH_RUSSIAN_SURNAME.lower()
N["JLa"], N["JLb"] = N["JL"][:4], N["JL"][4:]                # the surname a speech to text split in two
N["LLa"], N["LLb"] = N["LL"][:5], N["LL"][5:]
N["LLB"] = N["LLb"].capitalize()
for key in ("JLa", "JLb", "LLa", "LLb"):
    N[key.lower()] = N[key].lower()
N["JLS"] = " ".join(N["JLU"])                                # the surname spelled out, a letter at a time

MARK = "stage two of the invented plan"

DE_HEAD = ("Ja, also wir fangen mal an. Ich habe mir die Umgebung angeschaut und wir haben da noch ein paar offene "
           "Punkte. Genau, das Backup läuft, aber die Firewall ist noch nicht fertig.\n")
DE_TAIL = ("\nOkay, dann machen wir das so. Ich schicke euch das Protokoll nach dem Termin, und wir sehen uns in der "
           "nächsten Woche wieder. Danke euch, bis dann.\n")
EN_HEAD = ("Yeah, so let's start. I had a look at the environment and we still have a few open points. Right, the "
           "backup runs, but the firewall is not done yet.\n")
EN_TAIL = ("\nOkay, so we do it that way. I will send you the minutes after the call, and we meet again next week. "
           "Thanks, see you then.\n")
RU_HEAD = ("Да, ну давайте начнём. Я посмотрел окружение, и у нас есть ещё несколько открытых вопросов. Вот, бэкап "
           "работает, а сеть ещё не готова.\n")
RU_TAIL = ("\nНу ладно, так и сделаем. Я пришлю вам протокол после встречи, и мы увидимся на следующей неделе. "
           "Спасибо вам, пока.\n")


def _recorder(text: str) -> str:
    """The same text as a phone recorder writes it: no capital and no mark."""
    out = "".join(c for c in text.lower() if c.isalnum() or c in " \n-'{}_")
    return " ".join(out.split())


DE_LOW_HEAD, DE_LOW_TAIL = _recorder(DE_HEAD) + " ", " " + _recorder(DE_TAIL)
EN_LOW_HEAD, EN_LOW_TAIL = _recorder(EN_HEAD) + " ", " " + _recorder(EN_TAIL)
RU_LOW_HEAD, RU_LOW_TAIL = _recorder(RU_HEAD) + " ", " " + _recorder(RU_TAIL)


def txt(name, text):
    """A text file with `text` (the placeholders of N filled); the marker line proves the carrier was read."""
    def build(inbox):
        p = inbox / name
        p.write_text(text.format(**N) + "\n" + MARK + "\n", encoding="utf-8")
        return p
    return build


def _case(cid, carrier, name, text, values, keep):
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values], "keep": list(keep),
            "build": txt(name, text)}


def de(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "besprechung.txt", DE_HEAD + line + DE_TAIL, values, ("Backup", "Firewall", *keep))


def en(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "meeting.txt", EN_HEAD + line + EN_TAIL, values, ("backup", "firewall", *keep))


def ru(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "vstrecha.txt", RU_HEAD + line + RU_TAIL, values, ("бэкап", "окружение", *keep))


def de_low(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "aufnahme.txt", DE_LOW_HEAD + line + DE_LOW_TAIL, values,
                 ("backup", "firewall", "protokoll", *keep))


def en_low(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "recording.txt", EN_LOW_HEAD + line + EN_LOW_TAIL, values,
                 ("backup", "firewall", "minutes", *keep))


def ru_low(cid, carrier, line, values, keep=()):
    return _case(cid, carrier, "zapis.txt", RU_LOW_HEAD + line + RU_LOW_TAIL, values,
                 ("бэкап", "окружение", "протокол", *keep))


def raw(cid, carrier, name, text, values, keep=()):
    return _case(cid, carrier, name, text, values, keep)


def json_export(cid, carrier, segments, values, keep=()):
    """The JSON a diarising speech to text writes: a list of segments with a speaker and a text."""
    def build(inbox):
        p = inbox / "transcript.json"
        rows = [{"start": 4.0 * i, "end": 4.0 * i + 3.5, "speaker": s.format(**N), "text": t.format(**N)}
                for i, (s, t) in enumerate(segments)]
        rows.append({"start": 4.0 * len(rows), "end": 4.0 * len(rows) + 2, "speaker": "SPEAKER_00", "text": MARK})
        p.write_text(json.dumps({"segments": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        return p
    return {"id": cid, "carrier": carrier, "values": [v.format(**N) for v in values], "keep": list(keep), "build": build}


CASES = [
    # ------------------------------------------------------------------ a German recording without capitals
    de_low("de-low-full-name", "a first name and a surname, then the surname alone",
           "das hat mir der {j} {jl} gestern gesagt und der {jl} kennt die umgebung am besten",
           ["{jl}"], ["umgebung"]),
    de_low("de-low-surname-after-article", "a surname no list holds after an article, never with a first name",
           "frag da mal den {ml} der {ml} hat das damals gebaut",
           ["{ml}"], ["gebaut"]),
    de_low("de-low-short-surname", "a surname of four letters after an article",
           "die {al} hat das freigegeben und der {al} schicken wir auch das angebot",
           ["{al}"], ["angebot"]),
    de_low("de-low-title", "a surname after herr and frau",
           "herr {hl} und frau {ll} kommen später dazu",
           ["{hl}", "{ll}"], ["später"]),
    de_low("de-low-greeting-listed", "first names of the list after a greeting",
           "guten morgen {s} hallo {f} schön dass ihr da seid",
           ["{s}", "{f}"], ["schön"]),
    de_low("de-low-greeting-unlisted", "a first name no list holds after a greeting and after danke",
           "hallo {u1} hörst du uns danke {u1} jetzt geht es",
           ["{u1}"], ["jetzt"]),
    de_low("de-low-greeting-surname", "a surname after a greeting and a title",
           "guten morgen herr {jl} grüß gott frau {kl}",
           ["{jl}", "{kl}"], []),
    de_low("de-low-role", "a surname after a role",
           "unser projektleiter {hl} hat das sizing gemacht und die kollegin {kl} prüft die lizenzen",
           ["{hl}", "{kl}"], ["projektleiter", "sizing", "lizenzen"]),
    de_low("de-low-genitive", "a surname with the genitive s",
           "{jl}s skript startet die pods neu und das team vom {ml} macht das monitoring",
           ["{jl}", "{ml}"], ["skript", "monitoring"]),
    de_low("de-low-company", "two company short names",
           "die switches kommen von {ox} und {pz} macht den betrieb",
           ["{ox}", "{pz}"], ["switches", "betrieb"]),
    de_low("de-low-place", "a place of a site",
           "das rechenzentrum in {p1} hat zwei räume und der standort {p2} ist kalt",
           ["{p1}", "{p2}"], ["rechenzentrum", "standort"]),
    de_low("de-low-split", "a surname the tool split in two words",
           "das hat der {jla} {jlb} gesagt und die {lla} {llb} sieht das auch so",
           ["{jl}", "{ll}"], ["gesagt"]),
    de_low("de-low-glued", "a first name glued to its surname",
           "der account heißt {j}{jl} und das postfach {a}{al}",
           ["{jl}", "{al}"], ["account", "postfach"]),
    de_low("de-low-hyphen-surname", "a surname of two names with a hyphen",
           "frau {sl}-{hl} hat angerufen und die {sl}-{hl} will das angebot bis freitag",
           ["{sl}", "{hl}"], ["angerufen", "freitag"]),
    de_low("de-low-label", "a speaker label in lower case inside the running text",
           "sprecher {j} {jl} die pods laufen sprecherin {l} {ll} gut dann testen wir",
           ["{jl}", "{ll}"], ["pods"]),
    de_low("de-low-unlisted-first", "a first name no list holds with its surname",
           "der {u2} {fl} hat die firewall gebaut und {u2} kennt auch das netz",
           ["{u2}", "{fl}"], ["gebaut"]),
    _case("de-lowmarks-surnames", "a recording in lower case that kept its marks: surnames after an article",
          "aufnahme.txt",
          (DE_HEAD + "Ja, das hat der {jl} gesagt. Und die {ll} sieht das auch so, die {ll} war ja dabei." + DE_TAIL).lower(),
          ["{jl}", "{ll}"], ["backup", "firewall"]),
    _case("de-lowmarks-greeting", "a recording in lower case that kept its marks: names after a greeting",
          "aufnahme.txt",
          (DE_HEAD + "Guten Morgen, {u1}. Hallo {k}, hallo herr {rl}." + DE_TAIL).lower(),
          ["{u1}", "{k}", "{rl}"], ["backup"]),
    # ------------------------------------------------------------------ German with capitals, as a tool punctuates
    de("de-greeting-title", "surnames after a greeting and a title",
       "Guten Morgen Herr {JL}, guten Morgen Frau {LL}, schön dass Sie da sind.",
       ["{JL}", "{LL}"], ["schön"]),
    de("de-greeting-unlisted", "a first name no list holds after a greeting",
       "Hallo {U1}, hörst du uns? Danke {U1}, jetzt geht es. Servus {U2}!",
       ["{U1}", "{U2}"], ["jetzt"]),
    de("de-role-surname", "a surname after a role",
       "Unser Projektleiter {HL} hat das Sizing gemacht, und die Kollegin {KL} prüft die Lizenzen.",
       ["{HL}", "{KL}"], ["Projektleiter", "Sizing", "Lizenzen"]),
    de("de-role-apposition", "a surname after a role and an article",
       "Das macht bei uns der Netzwerker, der {FL}, und der {RL} macht Storage.",
       ["{FL}", "{RL}"], ["Netzwerker", "Storage"]),
    de("de-surname-opens-sentence", "a surname that opens a sentence",
       "{JL} meinte, das geht nicht. {KL} sieht das anders. {ML} war nicht dabei.",
       ["{JL}", "{KL}", "{ML}"], ["anders"]),
    de("de-lower-name-in-capital-text", "a surname the tool left in lower case in a text with capitals",
       "Ja, das hat der {jl} gesagt, und die {ll} auch. Der {jl} schickt uns das Angebot.",
       ["{jl}", "{ll}"], ["Angebot"]),
    de("de-split-capitals", "a surname the tool split in two words",
       "Das hat der {JLa} {JLb} gesagt, und die {LLa} {LLB} sieht das auch so.",
       ["{JL}", "{LL}"], ["gesagt"]),
    de("de-glued-capitals", "a first name glued to its surname",
       "Der Account heißt {J}{JL}, und das Postfach gehört {A}{AL}.",
       ["{JL}", "{AL}"], ["Account", "Postfach"]),
    de("de-spelled-out", "a surname the speaker spells out",
       "Mein Name ist {JL}, ich buchstabiere: {JLS}. Genau so.",
       ["{JL}"], ["buchstabiere"]),
    de("de-hyphen-surname", "a surname of two names with a hyphen",
       "Die {SL}-{HL} hat angerufen, und Frau {SL}-{HL} will das Angebot bis Freitag.",
       ["{SL}", "{HL}"], ["Angebot", "Freitag"]),
    de("de-genitive-surname", "a surname with the genitive s",
       "{JL}s Skript startet die Pods neu, und {ML}s Team macht das Monitoring.",
       ["{JL}", "{ML}"], ["Skript", "Monitoring"]),
    de("de-lower-after-preposition", "names the tool left in lower case after a preposition",
       "Ich habe mit {jl} gesprochen, und von {ll} kam nichts. Das liegt bei {ox}, glaube ich.",
       ["{jl}", "{ll}", "{ox}"], ["gesprochen"]),
    de("de-lower-unlisted-first", "first names no list holds, in lower case after a filler",
       "Dann frag doch mal {u1}, der kennt das. Und {u2} auch.",
       ["{u1}", "{u2}"], ["kennt"]),
    de_low("de-low-double-title", "a surname after two titles",
           "herr doktor {jl} und frau professor {ll} kommen später herr dr {kl} auch",
           ["{jl}", "{ll}", "{kl}"], ["später"]),
    de_low("de-low-greeting-short-surname", "a surname of four letters after a greeting, a role and a preposition",
           "hallo {al} hörst du uns danke {al} und der kollege {al} macht das mit {al} habe ich gesprochen",
           ["{al}"], ["gesprochen"]),
    de_low("de-low-preposition", "names after a preposition",
           "ich habe mit {jl} gesprochen und von {ll} kam nichts das liegt bei {ox} glaube ich",
           ["{jl}", "{ll}", "{ox}"], ["gesprochen"]),
    # ------------------------------------------------------------------ English
    en("en-lower-name-in-capital-text", "surnames the tool left in lower case in a text with capitals",
       "Yeah, ask {jl} about it, and then we talk to {ll} again. I had a call with {kl} yesterday.",
       ["{jl}", "{ll}", "{kl}"], ["yesterday"]),
    en_low("en-low-short-surname", "a surname of four letters after thanks, a preposition and before a verb",
           "thanks {al} can you hear us and i talked to {al} yesterday {al} said it is fine",
           ["{al}"], ["yesterday"]),
    en_low("en-low-full-name", "a first name and a surname, then the surname alone",
           "yeah so {j} {jl} told me yesterday and {jl} knows the setup best",
           ["{jl}"], ["setup"]),
    en_low("en-low-greeting", "first names after a greeting, one of them no list holds",
           "morning {l} thanks {h} can you hear us {u1} hello {u1}",
           ["{l}", "{h}", "{u1}"], []),
    en_low("en-low-role", "a surname after a role",
           "our architect {fl} did the sizing and our project manager {kl} signed it off",
           ["{fl}", "{kl}"], ["architect", "sizing", "project manager"]),
    en_low("en-low-title", "a surname after mister and miss",
           "mister {rl} asked for the sizing and miss {vl} checks the licences",
           ["{rl}", "{vl}"], ["sizing", "licences"]),
    en_low("en-low-company", "two company short names",
           "the switches come from {ox} and {pz} runs the operations",
           ["{ox}", "{pz}"], ["switches", "operations"]),
    en_low("en-low-this-is", "a speaker who says his name and his company",
           "hi this is {h} {hl} from {td} i run the platform team",
           ["{hl}", "{td}"], ["platform team"]),
    en_low("en-low-possessive", "a surname with a possessive",
           "{jl}'s script restarts the pods and nobody else knows it",
           ["{jl}"], ["script", "pods"]),
    en_low("en-low-split", "a surname the tool split in two words",
           "that was {jla} {jlb} who said that and {jla} {jlb} knows the network",
           ["{jl}"], ["network"]),
    en("en-greeting-title", "names after a greeting",
       "Good morning Mr {JL}. Thanks, {U1}, go ahead. Hello {U2}, can you hear us?",
       ["{JL}", "{U1}", "{U2}"], ["morning"]),
    en("en-role-surname", "a surname after a role",
       "Our architect {FL} did the sizing, and our CTO, {LL}, signed it off.",
       ["{FL}", "{LL}"], ["architect", "sizing", "CTO"]),
    en("en-surname-opens-sentence", "a surname that opens a sentence",
       "{JL} said it will not work. {KL} sees it differently.",
       ["{JL}", "{KL}"], ["differently"]),
    # ------------------------------------------------------------------ Russian: German names in Russian cases
    ru("ru-german-surname-cases", "German surnames in Cyrillic in three cases",
       "Лицензии надо спросить у {RJL}а, а с {RML_}ем мы говорили вчера. Письмо я отправлю {RHL}у.",
       ["{RJL}", "{RML_}", "{RHL}"], ["Лицензии", "Письмо"]),
    ru("ru-german-first-cases", "German first names in Cyrillic in three cases",
       "Я напишу {RJ}у и {RH}у, а {RM}а сегодня не будет. С {RS_}ой мы уже говорили.",
       ["{RJ}", "{RH}", "{RM}", "{RS_}"], ["сегодня"]),
    ru("ru-german-woman", "a woman with a German surname, which takes no ending",
       "{RS} {RSL} сказала, что сеть готова, и у {RS_}ы {RSL} есть доступ.",
       ["{RSL}", "{RS_}"], ["доступ"]),
    ru("ru-greeting", "names after a greeting",
       "Привет, {RJ}! Добрый день, {RH}. Спасибо, {RM}, слышно хорошо.",
       ["{RJ}", "{RH}", "{RM}"], ["слышно"]),
    ru("ru-role-surname", "a surname after a role",
       "Наш архитектор {RHL} сделал расчёт, а коллега {RSL} проверит лицензии.",
       ["{RHL}", "{RSL}"], ["архитектор", "лицензии"]),
    ru("ru-title", "a surname after господин and госпожа",
       "Господин {RHL} и госпожа {RSL} подойдут позже, а господину {RJL}у я напишу.",
       ["{RHL}", "{RSL}", "{RJL}"], ["позже"]),
    ru("ru-latin-names", "German names in Latin letters in a Russian talk",
       "У нас {J} {JL} отвечает за сеть, а лицензии спросим у {HL}.",
       ["{JL}", "{HL}"], ["лицензии"]),
    ru("ru-latin-names-with-endings", "German names in Latin letters with a Russian ending",
       "Спросим у {JL}а, напишем {ML}у, а созвон с {HL}'ом будет завтра.",
       ["{JL}", "{ML}", "{HL}"], ["завтра"]),
    ru("ru-labels", "speaker labels in Cyrillic",
       "{RJ} {RJL}: Привет всем, сервер готов.\n{RS}: Спасибо, я посмотрю.\n{RJ} {RJL}: Да, хорошо.\n{RS}: Ладно.",
       ["{RJL}", "{RS}"], ["сервер"]),
    ru("ru-russian-surname-cases", "a Russian surname no list holds in three cases",
       "Лицензии надо спросить у {RUS}а, я напишу {RUS}у. {RUS} обещал ответить.",
       ["{RUS}"], ["Лицензии"]),
    ru_low("ru-low-german-surname-cases", "German surnames in Cyrillic in three cases",
           "лицензии надо спросить у {rjl}а а с {rml_}ем мы говорили вчера письмо я отправлю {rhl}у",
           ["{rjl}", "{rml_}", "{rhl}"], ["лицензии", "письмо"]),
    ru_low("ru-low-german-first-cases", "German first names in Cyrillic in three cases",
           "я напишу {rj}у и {rh}у а {rm}а сегодня не будет с {rs_}ой мы уже говорили",
           ["{rj}", "{rh}", "{rm}", "{rs_}"], ["сегодня"]),
    ru_low("ru-low-greeting", "names after a greeting",
           "привет {rj} добрый день {rh} спасибо {rm} слышно хорошо",
           ["{rj}", "{rh}", "{rm}"], ["слышно"]),
    ru_low("ru-low-role-surname", "a surname after a role",
           "наш архитектор {rhl} сделал расчёт а коллега {rsl} проверит лицензии",
           ["{rhl}", "{rsl}"], ["архитектор", "лицензии"]),
    ru_low("ru-low-russian-surname-cases", "a Russian surname no list holds in three cases",
           "лицензии надо спросить у {rus}а я напишу {rus}у {rus} обещал ответить",
           ["{rus}"], ["лицензии"]),
    ru_low("ru-low-latin-names", "German names in Latin letters in lower case in a Russian recording",
           "у нас {j} {jl} отвечает за сеть а лицензии спросим у {hl}",
           ["{jl}", "{hl}"], ["лицензии"]),
    _case("ru-short-low-surname", "a short Russian call without capitals: a German surname in two cases", "call.txt",
          "да привет слышно меня\nну да слышно давайте начнём\nдоступ надо у {rjl}а спросить\n"
          "ладно я напишу {rjl}у а ты запиши\nугу записал спасибо\nну всё тогда пока\n",
          ["{rjl}"], ["доступ"]),
    ru("ru-name-opens-sentence", "German names in Cyrillic that open a sentence",
       "{RJ} сказал, что сеть готова. {RH} проверит лицензии. {RML} не пришёл.",
       ["{RJ}", "{RH}", "{RML}"], ["лицензии"]),
    ru("ru-labels-lower", "speaker labels in Cyrillic in lower case",
       "{rj}: привет всем, сервер готов.\n{rhl}: спасибо, я посмотрю.\n{rj}: да, хорошо.\n{rhl}: ладно.",
       ["{rj}", "{rhl}"], ["сервер"]),
    # ------------------------------------------------------------------ mixed
    de_low("mix-de-en-low", "German and English mixed in lower case",
           "ok cool der {jl} macht das dann right and {u1} can you send the sizing to {kl}",
           ["{jl}", "{u1}", "{kl}"], ["sizing"]),
    ru_low("mix-ru-en-low", "Russian with English words and a Latin name",
           "ну да {j} {jl} сказал что vpn готов а terraform ещё нет",
           ["{jl}"], ["vpn", "terraform"]),
    # ------------------------------------------------------------------ speaker labels
    raw("label-upper", "speaker labels in capitals", "transcript.txt",
        "{JU} {JLU}: Hallo zusammen, wir starten mit dem Netz.\n{LU} {LLU}: Gut, das VPC steht schon.\n"
        "{JU} {JLU}: Dann testen wir am Freitag.\n{LU} {LLU}: Ja, passt.",
        ["{JLU}", "{LLU}", "{JU}", "{LU}"], ["VPC", "Netz"]),
    raw("label-lower", "speaker labels in lower case", "transcript.txt",
        "{j} {jl}: hallo zusammen, wir starten mit dem netz.\n{l} {ll}: gut, das vpc steht schon.\n"
        "{j} {jl}: dann testen wir am freitag.\n{l} {ll}: ja, passt.",
        ["{jl}", "{ll}", "{j}", "{l}"], ["vpc", "netz"]),
    raw("label-arrows", "labels after two arrows, as captions write them", "captions.txt",
        ">> {J}: We start with the network.\n>> {K} {KL}: Good, the VPC is there.\n>> {J}: Then we test on Friday.\n"
        ">> {K} {KL}: Yes, fine.",
        ["{J}", "{K}", "{KL}"], ["VPC", "network"]),
    raw("label-arrows-upper", "labels in capitals after two arrows", "captions.txt",
        ">> {HU}: We start with the network.\n>> {KLU}: Good, the VPC is there.\n>> {HU}: Then we test on Friday.\n"
        ">> {KLU}: Yes, fine.",
        ["{HU}", "{KLU}"], ["VPC", "network"]),
    raw("label-brackets", "labels in square brackets", "transcript.txt",
        "[{J} {JL}] Wir starten mit dem Netz.\n[{U1}] Gut, das VPC steht schon.\n[{J} {JL}] Dann testen wir am "
        "Freitag.\n[{U1}] Ja, passt.",
        ["{J}", "{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-numbered-with-name", "a numbered speaker with the name in brackets", "transcript.txt",
        "Sprecher 1 ({J} {JL}): Wir starten mit dem Netz.\nSprecher 2 ({ML}): Gut, das VPC steht schon.\n"
        "Sprecher 1 ({J} {JL}): Dann testen wir am Freitag.\nSprecher 2 ({ML}): Ja, passt.",
        ["{JL}", "{ML}"], ["VPC", "Netz", "Sprecher 1"]),
    raw("label-initial", "labels with an initial", "transcript.txt",
        "{J} V.: Wir starten mit dem Netz.\nK. {KL}: Gut, das VPC steht schon.\n{J} V.: Dann testen wir am Freitag.\n"
        "K. {KL}: Ja, passt.",
        ["{J}", "{KL}"], ["VPC", "Netz"]),
    raw("label-dash", "labels after a dash", "transcript.txt",
        "- {U1}: Wir starten mit dem Netz.\n- {RL}: Gut, das VPC steht schon.\n- {U1}: Dann testen wir am Freitag.\n"
        "- {RL}: Ja, passt.",
        ["{U1}", "{RL}"], ["VPC", "Netz"]),
    raw("label-chat-angle", "labels in angle brackets, as a chat log writes them", "chat.log",
        "<{j}{jl}> wir starten mit dem netz\n<{u1}> gut, das vpc steht schon\n<{j}{jl}> dann testen wir am freitag\n"
        "<{u1}> ja, passt",
        ["{jl}", "{u1}"], ["vpc", "netz"]),
    raw("label-with-company", "a surname with the company in brackets", "protokoll.txt",
        "{JL} ({OX}): Wir starten mit dem Netz.\n{KL} ({PZ}): Gut, das VPC steht schon.\n{JL} ({OX}): Dann testen wir "
        "am Freitag.\n{KL} ({PZ}): Ja, passt.",
        ["{JL}", "{KL}", "{OX}", "{PZ}"], ["VPC", "Netz"]),
    raw("label-with-role", "a name with a role before the colon", "protokoll.txt",
        "{J} {JL}, Projektleiter: Wir starten mit dem Netz.\n{L} {LL}, Architektin: Gut, das VPC steht schon.\n"
        "{J} {JL}, Projektleiter: Dann testen wir am Freitag.",
        ["{JL}", "{LL}"], ["VPC", "Netz", "Projektleiter"]),
    raw("label-line-then-text", "the label on a line of its own, the text on the next", "transcript.txt",
        "{J} {JL}\nWir starten mit dem Netz.\n\n{U1} {KL}\nGut, das VPC steht schon.\n\n{J} {JL}\nDann testen wir "
        "am Freitag.\n\n{U1} {KL}\nJa, passt.",
        ["{JL}", "{U1}", "{KL}"], ["VPC", "Netz"]),
    raw("label-stamp-lower", "a stamp and a label in lower case", "transcript.txt",
        "00:00:01 {j} {jl}\nwir starten mit dem netz\n\n00:00:09 {u1}\ngut das vpc steht schon\n\n"
        "00:00:15 {j} {jl}\ndann testen wir am freitag\n\n00:00:21 {u1}\nja passt",
        ["{jl}", "{u1}"], ["vpc", "netz"]),
    raw("label-stamp-in-brackets", "the label before a stamp in brackets", "transcript.txt",
        "{J} {JL} [00:00:01]: Wir starten mit dem Netz.\n{U1} [00:00:09]: Gut, das VPC steht schon.\n"
        "{J} {JL} [00:00:15]: Dann testen wir am Freitag.\n{U1} [00:00:21]: Ja, passt.",
        ["{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-subtitle-block", "a subtitle file: number, time range, label and text", "meeting.srt",
        "1\n00:00:01,000 --> 00:00:04,000\n{J} {JL}: Wir starten mit dem Netz.\n\n"
        "2\n00:00:05,000 --> 00:00:09,000\n{U1}: Gut, das VPC steht schon.\n\n"
        "3\n00:00:10,000 --> 00:00:13,000\n{J} {JL}: Dann testen wir am Freitag.",
        ["{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-bold", "labels in bold with a stamp", "transcript.md",
        "**{J} {JL}** 00:03\nWir starten mit dem Netz.\n\n**{U1}** 00:09\nGut, das VPC steht schon.\n\n"
        "**{J} {JL}** 00:15\nDann testen wir am Freitag.\n\n**{U1}** 00:21\nJa, passt.",
        ["{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-surname-only", "surnames alone as labels", "transcript.txt",
        "{JL}: Wir starten mit dem Netz.\n{KL}: Gut, das VPC steht schon.\n{JL}: Dann testen wir am Freitag.\n"
        "{KL}: Ja, passt.",
        ["{JL}", "{KL}"], ["VPC", "Netz"]),
    raw("label-tab-column", "the label and the text in two columns with a tab", "transcript.tsv",
        "{J} {JL}\tWir starten mit dem Netz.\n{U1} {KL}\tGut, das VPC steht schon.\n{J} {JL}\tDann testen wir am "
        "Freitag.\n{U1} {KL}\tJa, passt.",
        ["{JL}", "{U1}", "{KL}"], ["VPC", "Netz"]),
    raw("label-lower-unlisted", "first names no list holds as labels in lower case", "transcript.txt",
        "{u1}: wir starten mit dem netz.\n{u2}: gut, das vpc steht schon.\n{u1}: dann testen wir am freitag.\n"
        "{u2}: ja, passt.",
        ["{u1}", "{u2}"], ["vpc", "netz"]),
    raw("label-speaker-line", "Speaker: and the name on a line of its own", "transcript.txt",
        "Speaker: {J} {JL}\nWir starten mit dem Netz.\n\nSpeaker: {U1}\nGut, das VPC steht schon.\n\n"
        "Speaker: {J} {JL}\nDann testen wir.\n\nSpeaker: {U1}\nJa, passt.",
        ["{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-voice-tag-lower", "voice tags of a subtitle file in lower case", "meeting.vtt",
        "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v {j} {jl}>wir brauchen zwei zonen</v>\n\n"
        "00:00:05.000 --> 00:00:09.000\n<v {u1}>dann läuft die datenbank als rds</v>",
        ["{jl}", "{u1}"], ["rds", "datenbank"]),
    raw("label-brackets-with-stamp", "the label and a stamp in round brackets", "transcript.txt",
        "({j} {jl}, 00:01) wir starten mit dem netz\n({u1}, 00:09) gut das vpc steht\n"
        "({j} {jl}, 00:15) dann testen wir\n({u1}, 00:21) ja passt",
        ["{jl}", "{u1}"], ["vpc", "netz"]),
    raw("label-before-dash", "the label before a dash", "transcript.txt",
        "{J} {JL} - Wir starten mit dem Netz.\n{U1} - Gut, das VPC steht schon.\n{J} {JL} - Dann testen wir am "
        "Freitag.\n{U1} - Ja, passt.",
        ["{JL}", "{U1}"], ["VPC", "Netz"]),
    raw("label-numbered-then-name", "a numbered speaker, a dash and the name", "transcript.txt",
        "Speaker 1 - {J} {JL}: Wir starten mit dem Netz.\nSpeaker 2 - {U1}: Gut, das VPC steht schon.\n"
        "Speaker 1 - {J} {JL}: Dann testen wir.\nSpeaker 2 - {U1}: Ja, passt.",
        ["{JL}", "{U1}"], ["VPC", "Netz", "Speaker 1", "Speaker 2"]),
    json_export("label-json-speaker", "the JSON of a diarising tool: the speaker field holds a name",
                [("{J} {JL}", "Wir starten mit dem Netz."), ("{u1}", "Gut, das VPC steht schon."),
                 ("{J} {JL}", "Dann testen wir am Freitag."), ("{u1}", "Ja, passt.")],
                ["{JL}", "{u1}"], ["VPC", "Netz"]),
    # ------------------------------------------------------------------ nobody is named: this must stay
    de_low("keep-de-low-tech", "a German recording with technical words and no name",
           "wir nehmen den elastic cloud server und kubernetes dazu terraform für die vpc und das peering über "
           "direct connect die datenbank läuft auf postgresql und das monitoring machen wir mit grafana und "
           "prometheus die playbooks sind in ansible",
           [], ["elastic cloud server", "kubernetes", "terraform", "peering", "direct connect", "postgresql",
                "grafana", "prometheus", "ansible", "playbooks", "datenbank"]),
    de_low("keep-de-low-acronyms", "a German recording with acronyms in lower case in the places of a person",
           "der vpn tunnel steht die elb hat zwei listener der eip hängt am nat gateway und die cce läuft der poc "
           "ist fertig das rfp kommt die tco rechnung auch frag den support und der sla sagt vier stunden",
           [], ["vpn", "elb", "eip", "cce", "poc", "rfp", "tco", "support", "sla"]),
    en_low("keep-en-low-acronyms", "an English recording with acronyms in lower case in the places of a person",
           "the vpn tunnel is up the elb has two listeners the eip sits on the nat gateway ask support and the sla "
           "says four hours the poc said nothing the cce knows the nodes",
           [], ["vpn", "elb", "eip", "poc", "sla", "cce", "support"]),
    de("keep-de-borrowed-verbs", "a German talk with English verbs and words in lower case after a cue",
       "Wir müssen das noch deployen und mergen, und mit kubectl geht das. Der pusht das dann, die committen heute, "
       "und rebasen auch. Das läuft mit systemd und containerd, mal schauen.",
       [], ["deployen", "mergen", "kubectl", "pusht", "committen", "systemd", "containerd", "schauen"]),
    en("keep-en-lower-words", "an English talk with tool names in lower case after a cue",
       "We run it with kubectl and systemd, and containerd too. Thanks everyone. Ask around, and tell everybody to "
       "upgrade, by tomorrow.",
       [], ["kubectl", "systemd", "containerd", "everyone", "around", "everybody", "upgrade", "tomorrow"]),
    de_low("keep-de-low-words", "a German recording with long ordinary words and no name",
           "das lastenheft und das pflichtenheft liegen vor das abnahmeprotokoll kommt nach dem wartungsfenster "
           "und der übergabepunkt ist am notstromaggregat die schnittstellenbeschreibung fehlt noch",
           [], ["lastenheft", "pflichtenheft", "abnahmeprotokoll", "wartungsfenster", "übergabepunkt",
                "notstromaggregat", "schnittstellenbeschreibung"]),
    de_low("keep-de-low-greetings", "German greetings and thanks that name nobody",
           "guten morgen zusammen hallo allerseits danke schön hallo leute danke kollegen grüß gott miteinander "
           "hallo ihr beiden danke vielmals guten morgen in die runde",
           [], ["zusammen", "allerseits", "schön", "leute", "kollegen", "miteinander", "beiden", "vielmals",
                "runde"]),
    de_low("keep-de-low-roles", "German roles with a verb or an ordinary word after them",
           "unser projektleiter kommt später der kollege meinte das passt unsere architektin prüft das sizing "
           "herr doktor wir machen weiter die kollegin übernimmt den betrieb unser projektleiter intern klärt das",
           [], ["kommt", "meinte", "prüft", "später", "sizing", "übernimmt", "betrieb", "intern", "klärt"]),
    de("keep-de-greetings", "German greetings and thanks that name nobody",
       "Guten Morgen zusammen. Hallo allerseits, danke schön. Hallo Leute, danke Kollegen. Grüß Gott miteinander. "
       "Guten Morgen in die Runde.",
       [], ["zusammen", "allerseits", "schön", "Leute", "Kollegen", "miteinander", "Runde"]),
    de("keep-de-roles", "German roles with a verb or an ordinary word after them",
       "Unser Projektleiter kommt später. Der Kollege meinte, das passt. Unsere Architektin prüft das Sizing. "
       "Unser Projektleiter Infrastruktur klärt das, und die Kollegin Einkauf weiß Bescheid.",
       [], ["kommt", "meinte", "prüft", "Sizing", "Infrastruktur", "Einkauf", "Bescheid"]),
    en_low("keep-en-low-tech", "an English recording with technical words and no name",
           "we take the elastic cloud server and kubernetes plus terraform for the vpc and the peering over "
           "direct connect the database runs on postgresql and we do the monitoring with grafana and prometheus "
           "the playbooks are in ansible",
           [], ["elastic cloud server", "kubernetes", "terraform", "peering", "direct connect", "postgresql",
                "grafana", "prometheus", "ansible", "playbooks", "database"]),
    en_low("keep-en-low-greetings", "English greetings, thanks and roles that name nobody",
           "good morning everyone thanks all hello team thanks guys hi folks morning everybody our architect signed "
           "it off our project manager wants numbers mister chairman we go on thanks again",
           [], ["everyone", "team", "guys", "folks", "everybody", "architect", "signed", "numbers", "chairman",
                "again"]),
    en("keep-en-greetings", "English greetings, thanks and roles that name nobody",
       "Good morning everyone. Thanks all. Hello team, thanks guys. Hi folks. Our architect signed it off, and our "
       "project manager wants numbers.",
       [], ["everyone", "team", "guys", "folks", "architect", "signed", "numbers"]),
    ru_low("keep-ru-low-words", "a Russian recording with ordinary and technical words and no name",
           "привет всем доброе утро коллеги спасибо большое наш архитектор сделал расчёт а коллега проверит "
           "лицензии сервер и кластер готовы виртуалки переедут в субботу а хранилище позже",
           [], ["привет", "коллеги", "большое", "архитектор", "расчёт", "лицензии", "сервер", "кластер", "субботу",
                "хранилище"]),
    ru("keep-ru-greetings", "Russian greetings, thanks and roles that name nobody",
       "Привет всем. Доброе утро, коллеги. Спасибо большое. Наш архитектор сделал расчёт, а коллега проверит "
       "лицензии. Господин председатель, мы продолжаем.",
       [], ["привет", "коллеги", "большое", "архитектор", "расчёт", "лицензии", "председатель"]),
    raw("keep-neutral-labels", "neutral speaker labels in three languages", "transcript.txt",
        "Sprecher 1: Hallo zusammen, wir starten mit dem Netz.\nSprecherin 2: Gut, das VPC steht schon.\n"
        "Moderator: Dann testen wir am Freitag.\nKunde: Ja, passt.\nSprecher 1: Danke.\nSprecherin 2: Gerne.\n"
        "Moderator: Weiter.\nKunde: Okay.\nSpeaker A: We go on.\nInterviewer: Fine.\nSpeaker A: Thanks.\n"
        "Interviewer: Sure.\nСпикер 1: Продолжаем.\nВедущий: Хорошо.\nСпикер 1: Спасибо.\nВедущий: Ладно.",
        [], ["Sprecher 1", "Sprecherin 2", "Moderator", "Kunde", "Speaker A", "Interviewer", "Спикер 1", "Ведущий",
             "VPC"]),
    raw("keep-neutral-labels-upper", "neutral labels in capitals and after arrows", "captions.txt",
        ">> SPEAKER 1: We start with the network.\n>> MODERATOR: Good, the VPC is there.\n>> SPEAKER 1: Then we "
        "test on Friday.\n>> MODERATOR: Yes, fine.\n[Applause]\n[Music]\n>> CUSTOMER: Thanks.\n>> CUSTOMER: Bye.",
        [], ["SPEAKER 1", "MODERATOR", "CUSTOMER", "VPC", "Applause", "Music"]),
]
