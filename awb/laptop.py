"""The laptop edition (task lc-laptop-clean, the owner's yes of 2026-10-22): `awb clean` on a plain Linux, his work
laptop with Ubuntu under WSL, with no vault daemon, no key service and no work user.

One folder holds everything the laptop keeps, `AWB_LAPTOP_HOME` or `~/awb-laptop`:

    vault/            700  only on the laptop, never copied anywhere
      register.tsv    600  his customers' written forms (the format of awb/register.py)
      issued.txt      600  the customer codes registered without a form, one per line
      maps/<tcp-xxxx>/<stamp>.tsv
                      600  token, class and value of every replacement of one run of awb clean
    tmp/              700  the temporary folders of the readers (awb/extract) and of the uploads of the page
    project                the current project of `awb clean use tcp-xxxx` (task LC4)
    last-run/<tcp-xxxx>    the reports of the last run of `awb clean` in that project, for `awb clean put`
    layout-root            the layout root of `awb clean layout` (task R6), one line

The work folders of the projects are `AWB_WORK_HOME` or `~/work`, one `tcp-xxxx` folder each. Once a layout root is
set (presentations/reports-design/DESIGN.md §3.3) a project lives in `<root>/YYYY-MM/tcp-xxxx/` with `private/`,
`clean/`, `out/` and `_archive/`: its work folder is `clean/` there, the month is that of the folder found under the
root, else the one `awb clean use` was given or found in the bucket.

Nothing here opens a network connection. Nothing here prints a form or a value: lines carry codes and counts.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

from awb import codes, portable, register

HOME_ENV = "AWB_LAPTOP_HOME"
DEFAULT_HOME = "~/awb-laptop"
ISSUED = "issued.txt"
WORK_ENV = "AWB_WORK_HOME"
DEFAULT_WORK = "~/work"
CURRENT = "project"
LAYOUT = "layout-root"
LAYOUT_KINDS = ("private", "clean", "out")
"""The folders of a project in the layout; `_archive` is made by the apply of a move plan only."""
LAST_RUN = "last-run"
PUT_ENV = ("AWB_OBS_AK", "AWB_OBS_SK")
"""The environment variables of `awb clean --put`: the access key and the secret key of his own IAM user."""
PUT_OPTIONAL_ENV = ("AWB_OBS_BUCKET", "AWB_OBS_REGION")
"""Optional: the bucket (default awb) and the region (default eu-de)."""


class LaptopError(Exception):
    """A step of the laptop edition cannot run. The message carries codes and counts, never a form or a value."""


def home() -> Path:
    return Path(os.environ.get(HOME_ENV) or DEFAULT_HOME).expanduser()


def _dir(path: Path, mode: int = 0o700) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    portable.chmod(path, mode)                          # Windows: the ACL of the user profile (B-138)
    return path


def vault() -> Path:
    return home() / "vault"


def register_path() -> Path:
    return vault() / "register.tsv"


def tmp_dir() -> Path:
    return _dir(home() / "tmp")


def init() -> list[str]:
    """The folders of the laptop and an empty register; a second run leaves what is there."""
    _dir(home())
    _dir(vault())
    _dir(vault() / "maps")
    tmp_dir()
    if not register_path().exists():
        register.save(register_path(), [])
    entries = register.load(register_path())
    return ["laptop: %s" % home(), "vault: %s (700, only on this laptop)" % vault(),
            "register: %d forms of %d codes" % (len(entries), len(register.codes(entries))),
            "for --put set %s and %s (his own key; optional %s)" % (PUT_ENV[0], PUT_ENV[1],
                                                                   " and ".join(PUT_OPTIONAL_ENV))]


_RU_SOUNDS = (("tsch", ("ч",)), ("sch", ("ш",)), ("ch", ("х", "ч")), ("ck", ("к",)), ("ph", ("ф",)), ("th", ("т",)),
              ("sh", ("ш",)), ("qu", ("кв",)), ("ei", ("ай", "ей")), ("ai", ("ай",)), ("eu", ("ой", "ею")), ("äu", ("ой",)), ("ie", ("и",)),
              ("ja", ("я",)), ("ju", ("ю",)), ("je", ("е",)), ("tz", ("ц",)), ("a", ("а",)), ("b", ("б",)), ("c", ("к", "ц")),
              ("d", ("д",)), ("e", ("е", "э")), ("f", ("ф",)), ("g", ("г",)), ("h", ("х", "г")), ("i", ("и",)), ("j", ("й",)), ("k", ("к",)),
              ("l", ("л", "ль")), ("m", ("м",)), ("n", ("н",)), ("o", ("о",)), ("p", ("п",)), ("q", ("к",)), ("r", ("р",)), ("s", ("с", "з")),
              ("t", ("т",)), ("u", ("у",)), ("v", ("в", "ф")), ("w", ("в",)), ("x", ("кс",)), ("y", ("и", "й")), ("z", ("ц", "з")),
              ("ä", ("е", "э")), ("ö", ("е", "ё")), ("ü", ("ю", "у")), ("ß", ("с",)))
RU_MIN_LETTERS = 5
RU_SPELLINGS = 24


def russian_spellings(form: str) -> list[str]:
    """How a Russian transcript writes a Latin company or person name by its sound (Musterwerk: мустерверк), at most
    RU_SPELLINGS of them, the likeliest first. Empty for a name of fewer than RU_MIN_LETTERS letters, one with a digit
    and one whose spelling is a plain Russian word: a short or plain one would hit ordinary words."""
    from awb.intake.wipe import lexicon

    low = " ".join(form.casefold().split())
    if len(low) < RU_MIN_LETTERS or not re.fullmatch(r"[a-zäöüß]+(?:[ -][a-zäöüß]+)*", low):
        return []
    out = [("", 0)]
    i = 0
    while i < len(low):
        if low[i] in " -":
            step, options = 1, (low[i],)
        elif low.startswith(("st", "sp"), i) and (i == 0 or low[i - 1] in " -"):
            step, options = 1, ("ш", "с")
        else:
            key, options = next((k, v) for k, v in _RU_SOUNDS if low.startswith(k, i))
            step = len(key)
            if step == 1 and low[i + 1:i + 2] == low[i] and low[i] not in "aeiouäöü":
                options, step = options[:1] + (options[0] * 2,), 2      # Müller: мюлер, мюллер
        out = sorted(((s + o, cost + n) for s, cost in out for n, o in enumerate(options)),
                     key=lambda x: x[1])[:RU_SPELLINGS]
        i += step
    return [s for s, _ in out if not all(w in lexicon._RUSSIAN_KNOWN for w in re.split(r"[ -]", s))]


def entries() -> list[register.Entry]:
    """The register of the laptop as a run reads it: the typed forms, for a company typed with its legal form the
    name without it (`short_name`), and for both how a Russian transcript spells them (`russian_spellings`), unless
    it is typed as a form already."""
    if not register_path().exists():
        return []
    typed = register.load(register_path())
    have = {register.normalised(e.form) for e in typed}
    out = list(typed)
    for e in typed:
        short = short_name(e.form) if e.status == "active" else None
        if short and register.normalised(short) not in have:
            have.add(register.normalised(short))
            out.append(register.Entry(e.code, e.kind, short, e.added, e.status))
        for word in telling_words(e.form) if e.status == "active" and e.kind == "CUST" else ():
            if register.normalised(word) not in have:
                have.add(register.normalised(word))
                out.append(register.Entry(e.code, e.kind, word, e.added, e.status))
    for e in list(out):
        for spelled in russian_spellings(e.form) if e.status == "active" else ():
            if register.normalised(spelled) not in have:
                have.add(register.normalised(spelled))
                out.append(register.Entry(e.code, e.kind, spelled, e.added, e.status))
    return out


def customer_of(project: str) -> str:
    """CUST- and the four characters of the project code: the one code per project of the host."""
    if not codes.is_project_code(project or "") or not project.startswith("tcp-"):
        raise LaptopError("a project code reads tcp-xxxx")
    return "CUST-" + project.split("-", 1)[1].upper()


def work_root() -> Path:
    return Path(os.environ.get(WORK_ENV) or DEFAULT_WORK).expanduser()


def layout_root() -> Path | None:
    """The layout root of `awb clean layout`, None when none is set."""
    try:
        text = (home() / LAYOUT).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(text) if text else None


def save_layout(root: Path) -> None:
    init()
    fd = os.open(home() / LAYOUT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(str(root) + "\n")


def _month(text: str) -> bool:
    return len(text) == 7 and text[4] == "-" and text[:4].isdigit() and text[5:].isdigit() and "01" <= text[5:] <= "12"


def layout_project(project: str) -> Path | None:
    """The folder of `project` under the layout root (`<root>/YYYY-MM/tcp-xxxx/`), the newest month when there are
    several; None without a layout root or without such a folder."""
    customer_of(project)
    root = layout_root()
    if root is None:
        return None
    try:
        months = sorted((d.name for d in root.iterdir() if d.is_dir() and _month(d.name)), reverse=True)
    except OSError:
        return None
    for m in months:
        if (root / m / project).is_dir():
            return root / m / project
    return None


def layout_dir(project: str, month: str | None = None) -> Path:
    """The folder of `project` in the layout: the one found, else under `month`, else under this month."""
    found = layout_project(project)
    if found is not None:
        return found
    root = layout_root()
    if root is None:
        raise LaptopError("no layout root: set it once with awb clean layout ROOT")
    if month is not None and not _month(month):
        raise LaptopError("a month reads YYYY-MM")
    return root / (month or datetime.now().strftime("%Y-%m")) / project


def work_dir(project: str) -> Path:
    """The work folder of `project`: `clean/` of its layout folder once a layout root is set, else
    `~/work/tcp-xxxx`."""
    customer_of(project)
    if layout_root() is not None:
        return layout_dir(project) / "clean"
    return work_root() / project


def clean_dir(project: str) -> Path:
    """Where `awb clean` writes the clean copies of `project` by default: the work folder itself in the layout, else
    `clean/` of the work folder."""
    folder = work_dir(project)
    return folder if layout_root() is not None else folder / "clean"


def use(project: str, month: str | None = None) -> Path:
    """`awb clean use tcp-xxxx`: the current project of this laptop and its work folder (made when missing). In the
    layout the folders private/, clean/ and out/ of the project are made, under `month` when the project has no
    folder there yet."""
    customer_of(project)
    init()
    if layout_root() is not None:
        base = layout_dir(project, month)
        for kind in LAYOUT_KINDS:
            (base / kind).mkdir(parents=True, exist_ok=True)
        folder = base / "clean"
    else:
        folder = work_dir(project)
        folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(home() / CURRENT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(project + "\n")
    return folder


def current() -> str | None:
    try:
        text = (home() / CURRENT).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text if codes.is_project_code(text) and text.startswith("tcp-") else None


def project_of_dir(cwd: Path | None = None) -> str | None:
    """The project whose work folder holds `cwd` (the folder itself or one below it) or whose layout folder
    `<root>/YYYY-MM/tcp-xxxx/` holds it."""
    here = os.path.abspath(cwd or Path.cwd())
    root = layout_root()
    if root is not None:
        try:
            rel = Path(here).relative_to(os.path.abspath(root))
        except ValueError:
            rel = None
        if rel is not None and len(rel.parts) >= 2 and _month(rel.parts[0]):
            code = rel.parts[1]
            if codes.is_project_code(code) and code.startswith("tcp-"):
                return code
    try:
        rel = Path(here).relative_to(os.path.abspath(work_root()))
    except ValueError:
        return None
    first = rel.parts[0] if rel.parts else ""
    return first if codes.is_project_code(first) and first.startswith("tcp-") else None


def resolve_project(given: str | None, cwd: Path | None = None) -> tuple[str, str]:
    """The project of a run and where it came from: --project, the work folder of the current directory, or the
    project of `awb clean use`. Raises when there is none."""
    if given:
        customer_of(given)
        return given, "--project"
    here = project_of_dir(cwd)
    if here:
        return here, "the folder"
    saved = current()
    if saved:
        return saved, "awb clean use"
    raise LaptopError("no project: name it once with awb clean use tcp-xxxx (or --project tcp-xxxx)")


def record_run(project: str, reports: list[Path]) -> None:
    """The reports of the last run of `project`, for `awb clean put`."""
    folder = _dir(home() / LAST_RUN)
    fd = os.open(folder / project, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join("%s\n" % os.path.abspath(r) for r in reports))


def last_run(project: str) -> list[Path]:
    try:
        text = (home() / LAST_RUN / project).read_text(encoding="utf-8")
    except OSError:
        return []
    return [Path(line) for line in text.splitlines() if line.strip()]


def _issued() -> set[str]:
    try:
        return {line.strip() for line in (vault() / ISSUED).read_text(encoding="utf-8").splitlines() if line.strip()}
    except OSError:
        return set()


def known(customer: str) -> bool:
    """The customer has an active form in the laptop register or was registered without one."""
    return customer in _issued() or any(e.code == customer and e.status == "active" for e in entries())


def short_name(form: str) -> str | None:
    """The name of a company without its legal form (the way people say it), when it still tells the company: one word
    at least is in no word list. A talk says the name, never the GmbH (the owner's first test on the Mac, 2026-12-14)."""
    from awb.intake.wipe import basic, lexicon

    m = re.fullmatch(r"(?P<name>.*?\S)[ \t]*,?[ \t]+(?:%s)" % basic._FORM_ALT, form)
    if not m:
        return None
    name = m.group("name").rstrip(" ,&")
    words = re.findall(r"[^\W\d_]{4,}", name)
    return name if any(not lexicon._known_word(w) and not lexicon._dictionary_word(w) for w in words) else None


def telling_words(form: str) -> list[str]:
    """The words of a company name of two words or more that tell it alone (Labor Vrelkam GmbH: Vrelkam): five letters
    or more with a capital, no word of any list, no compound of two words. A talk says one of them."""
    from awb.intake.wipe import basic, lexicon, talk

    words = re.findall(r"[^\W\d_]+", re.sub(r"[ \t,]+(?:%s)$" % basic._FORM_ALT, "", form))
    if len(words) < 2:
        return []
    return [w for w in words if len(w) >= 5 and w[:1].isupper() and not lexicon._known_word(w)
            and not lexicon._dictionary_word(w) and w.casefold() not in lexicon._FIRST_NAMES
            and w.casefold() not in talk.TALK_WORDS and not talk._compound(w.casefold())]


def ask_forms(customer: str, read=None, tty=None, say=print) -> int:
    """`awb clean register CUST-XXXX`: the written forms typed on the terminal once, one per line, an empty line
    ends; an empty first line registers the code without a form. Nothing is echoed back. Returns the forms added."""
    if not (codes.is_code(customer) and codes.kind_of(customer) == "CUST" and customer.count("-") == 1):
        raise LaptopError("a customer code reads CUST-XXXX")
    if not (tty if tty is not None else (sys.stdin.isatty() and sys.stdout.isatty())):
        raise LaptopError("awb clean register asks for the forms on the terminal: run it in your own terminal")
    init()
    read = read or (lambda: sys.stdin.readline())
    say("Type the written forms of %s, one per line: the full name, the short name, an acronym, the domain, other "
        "spellings; an empty line ends. An empty first line registers it without a form." % customer)
    added = 0
    while True:
        line = read()
        if not line or not line.strip():
            break
        try:
            register.add(register_path(), customer, "CUST", line.rstrip("\r\n"))
            added += 1
        except register.RegisterError:
            say("that line cannot go into the register (brackets, pipes, hashes or a form it holds already); type "
                "it again or end with an empty line")
    if not added and customer not in _issued():
        fd = os.open(vault() / ISSUED, os.O_WRONLY | os.O_CREAT | os.O_APPEND | portable.BINARY, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(customer + "\n")
    say("registered %d form(s) of %s" % (added, customer) if added else "%s registered without a form" % customer)
    return added


def write_map(project: str, rows: list[tuple[str, str, str, str]]) -> Path | None:
    """The mapping of one run (token, class, value, output file) into vault/maps/<project>/<stamp>.tsv, mode 600.
    None when the run replaced nothing."""
    if not rows:
        return None
    folder = _dir(_dir(vault() / "maps") / project)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    path, n = folder / ("%s.tsv" % stamp), 1
    while path.exists():
        n += 1
        path = folder / ("%s-%d.tsv" % (stamp, n))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | portable.BINARY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("token\tclass\tvalue\tfile\n")
        for row in rows:
            fh.write("\t".join(" ".join(str(c).split()) for c in row) + "\n")
    return path


# --------------------------------------------------------------------------- the shell lines (task ZS, 2026-10-30)
# oh-my-zsh replaces ~/.zshrc when it is installed, so lines added there are lost: awb was "command not found" and
# the proxy of ~/.config/winrelay.sh was not set. The laptop writes the lines for bash into ~/.bashrc once (a
# marked block) and, when ~/.oh-my-zsh exists, into its own file in the custom folder, which oh-my-zsh reads after
# ~/.zshrc. ~/.zshrc is never touched. `awb clean shell` writes them; `awb init --laptop` and `awb clean init` name
# that command while a line is missing, so a run of init never writes into a home it was not asked to.

SHELL_BEGIN = "# >>> awb clean init: PATH and the proxy relay >>>"
SHELL_END = "# <<< awb clean init <<<"
SHELL_LINES = (
    'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac',
    'if [ -f "$HOME/.config/winrelay.sh" ]; then . "$HOME/.config/winrelay.sh"; fi',
)
RELAY = ".config/winrelay.sh"
ZSH_FILE = "awb.zsh"


def user_home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _tilde(path: Path) -> str:
    h = str(user_home())
    return "~" + str(path)[len(h):] if str(path).startswith(h + "/") else str(path)


def shell_block() -> str:
    return "\n".join((SHELL_BEGIN,) + SHELL_LINES + (SHELL_END,)) + "\n"


def oh_my_zsh() -> Path:
    return user_home() / ".oh-my-zsh"


def zsh_file() -> Path:
    custom = os.environ.get("ZSH_CUSTOM")
    return (Path(custom).expanduser() if custom else oh_my_zsh() / "custom") / ZSH_FILE


def relay_script() -> Path:
    return user_home() / RELAY


def shell_setup() -> list[str]:
    """The PATH line of ~/.local/bin and the source line of ~/.config/winrelay.sh for bash and, with oh-my-zsh, for
    zsh. A second run changes nothing."""
    out = []
    bashrc = user_home() / ".bashrc"
    try:
        text = bashrc.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    if _bash_has_lines(text):
        out.append("bash: %s has the PATH and proxy lines" % _tilde(bashrc))
    else:
        with open(bashrc, "a", encoding="utf-8") as fh:
            fh.write(("\n" if text and not text.endswith("\n") else "") + shell_block())
        out.append("bash: the PATH and proxy lines added to %s" % _tilde(bashrc))
    if oh_my_zsh().is_dir():
        target = zsh_file()
        want = "# written by awb clean init; oh-my-zsh reads it after ~/.zshrc\n" + shell_block()
        try:
            same = target.read_text(encoding="utf-8") == want
        except OSError:
            same = False
        if same:
            out.append("zsh: %s has the PATH and proxy lines" % _tilde(target))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name("." + ZSH_FILE + ".part")
            part.write_text(want, encoding="utf-8")
            os.replace(part, target)
            out.append("zsh: the PATH and proxy lines written to %s (open a new terminal)" % _tilde(target))
    return out


def _bash_has_lines(text: str) -> bool:
    return SHELL_BEGIN in text or (".local/bin" in text and "winrelay.sh" in text)


def scripts_dir() -> Path:
    """The folder of awb.exe on Windows: the Scripts folder of the user site for pip install --user, else the one of
    the Python itself."""
    import sysconfig

    scheme = "nt_user" if portable.user_install() else sysconfig.get_default_scheme()
    return Path(sysconfig.get_path("scripts", scheme))


def _on_path(folder: Path) -> bool:
    want = os.path.normcase(os.path.normpath(str(folder)))
    return any(os.path.normcase(os.path.normpath(p)) == want for p in os.environ.get("PATH", "").split(os.pathsep) if p)


def powershell_lines() -> list[str]:
    """`awb clean shell` on Windows (B-138): the PowerShell lines that put the Scripts folder of awb.exe on the user
    PATH and name the poppler folder in AWB_POPPLER, for the user only, nothing written by this command."""
    from awb import portable

    scripts = scripts_dir()
    out = ["# PowerShell, as your own user (no admin); each line once, then open a new PowerShell window"]
    if _on_path(scripts):
        out.append("# PATH: has %s already" % scripts)
    else:
        out.append('[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", '
                   '"User") + ";%s", "User")' % scripts)
    poppler = os.environ.get(portable.POPPLER_ENV)
    if poppler:
        out.append("# AWB_POPPLER: set to %s" % poppler)
    else:
        out.append("# the bin folder of the poppler-windows zip (%s), where you unpacked it:" % portable.POPPLER_URL)
        out.append('[Environment]::SetEnvironmentVariable("AWB_POPPLER", "C:\\Tools\\poppler\\Library\\bin", '
                   '"User")')
    out.append("# then: awb clean doctor")
    return out


def shell_missing() -> str | None:
    """The line of `awb init --laptop` while the PATH and proxy lines are missing in a shell, else None."""
    from awb import portable

    if portable.windows():
        if _on_path(scripts_dir()):
            return None
        return "shell: the Scripts folder of awb is not on PATH; awb clean shell prints the PowerShell lines"
    try:
        bash = _bash_has_lines((user_home() / ".bashrc").read_text(encoding="utf-8"))
    except OSError:
        bash = False
    if bash and (not oh_my_zsh().is_dir() or zsh_file().exists()):
        return None
    return "shell: the PATH and proxy lines are missing; add them with awb clean shell"


def shell_hint() -> str | None:
    """The one line of `awb clean doctor` about the shell: what is missing and the one command that fixes it."""
    if Path(os.environ.get("SHELL") or "").name == "zsh" and oh_my_zsh().is_dir() and not zsh_file().exists():
        return ("shell: zsh with oh-my-zsh and no %s, so PATH and the proxy are lost; fix: awb clean shell, then open "
                "a new terminal" % _tilde(zsh_file()))
    if relay_script().is_file() and not (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")):
        return "proxy: HTTPS_PROXY is not set and %s is there; fix: . %s" % ((_tilde(relay_script()),) * 2)


def init_lines() -> list[str]:
    """What `awb init --laptop` and `awb clean init` print."""
    missing = shell_missing()
    return init() + ([missing] if missing else [])
    return None
