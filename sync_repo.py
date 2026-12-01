# -*- coding: utf-8 -*-
"""
sync_repo.py — commit + push deste checkout sem gravar o token no git config.

    py -3 sync_repo.py "mensagem do commit"

O que faz, nesta ordem:
  1. git add -A (respeitando o .gitignore)
  2. commit (se houver algo)
  3. fetch + rebase — o robô da nuvem commita JSONs a cada ~15-60 min,
     então SEMPRE pode haver commit remoto novo entre o clone e o push
  4. push, injetando o GITHUB_TOKEN só no comando (não fica em .git/config)

Token: env GITHUB_TOKEN, ou o .env da pasta de dados do PCM (OneDrive),
procurado em PCM_PROG_DIR e nos layouts de OneDrive conhecidos.
    py -3 sync_repo.py --onde-token   # diz qual .env seria usado, sem mostrar o token
    py -3 sync_repo.py "fix: ..." --so js/arquivo.js   # publica só os caminhos listados
"""
import glob
import os
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

AQUI = os.path.dirname(os.path.abspath(__file__))
OWNER_REPO = "fillipefigueiro-source/gridco-pcm-data"
_SUB = os.path.join("4. O&M", "11.Pré-Operação", "6. PCM", "09. Programação Semanal")
ENV_PCM = os.path.join(os.path.expanduser("~"), "GRID CO", "GRID CO. - Gridco", _SUB, ".env")


def _candidatos_env():
    """Onde o .env da pasta do PCM pode estar, na ordem de preferência.
    O caminho fixo antigo (ENV_PCM) não existe em todas as máquinas: na do
    Fabrício a pasta vem como atalho do SharePoint dentro de
    'OneDrive - GRID CO\\Shortcuts\\GRID CO_ - 4. O&M\\...' (01/12/2026, o push
    do relatório executivo falhou com "GITHUB_TOKEN não encontrado")."""
    home = os.path.expanduser("~")
    c = []
    pd = os.environ.get("PCM_PROG_DIR", "").strip()
    if pd:
        c.append(os.path.join(pd, ".env"))
    c.append(ENV_PCM)
    for raiz in ("GRID CO", "Grid Co. - Gridco", "OneDrive - GRID CO", "OneDrive - Grid Co", "OneDrive - Gridco"):
        c.append(os.path.join(home, raiz, _SUB, ".env"))
        c.append(os.path.join(home, raiz, "Grid Co. - Gridco", _SUB, ".env"))
    # atalho do SharePoint no OneDrive: '<OneDrive>\Shortcuts\<nome do atalho de 4. O&M>\...'
    c += sorted(glob.glob(os.path.join(home, "OneDrive*", "Shortcuts", "*4. O&M*",
                                       "11.Pré-Operação", "6. PCM", "09. Programação Semanal", ".env")))
    vistos = []
    for p in c:
        if p not in vistos:
            vistos.append(p)
    return vistos


def _ler_token(caminho):
    for ln in open(caminho, encoding="utf-8-sig"):
        if ln.strip().startswith("GITHUB_TOKEN"):
            return ln.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def token(com_origem=False):
    t = os.environ.get("GITHUB_TOKEN")
    if t:
        return (t, "variável de ambiente") if com_origem else t
    for p in _candidatos_env():
        try:
            if os.path.isfile(p):
                t = _ler_token(p)
                if t:
                    return (t, p) if com_origem else t
        except OSError:
            continue
    return (None, None) if com_origem else None


def _redigir(texto, tok):
    """NUNCA imprimir o token — nem em erro (a 1ª versão vazou no log)."""
    return (texto or "").replace(tok, "***TOKEN***") if tok else (texto or "")


_TOK_ATUAL = [None]


def git(*args, ok_codes=(0,)):
    r = subprocess.run(["git", "-C", AQUI, *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode not in ok_codes:
        tok = _TOK_ATUAL[0]
        print(_redigir(r.stdout, tok)); print(_redigir(r.stderr, tok))
        raise SystemExit(_redigir(f"git {' '.join(args[:2])} falhou ({r.returncode})", tok))
    return r.stdout.strip()


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--onde-token":
        tok, origem = token(com_origem=True)
        print("token encontrado em: " + origem if tok else "token NÃO encontrado")
        return 0 if tok else 1
    # --so <arquivos...>: publica SÓ esses caminhos. O checkout costuma ter saídas
    # locais soltas (_auto_*, _nuvem_*, prints de conferência) que o add -A levaria
    # junto (01/12/2026). Sem --so, o comportamento antigo continua.
    args = sys.argv[1:]
    so = []
    if "--so" in args:
        i = args.index("--so")
        so, args = args[i + 1:], args[:i]
        if not so:
            print("ERRO: --so sem arquivos.")
            return 1
    msg = args[0] if args else "chore: atualiza scripts do PCM"
    tok = token()
    if not tok:
        print("ERRO: GITHUB_TOKEN não encontrado. Procurado na variável de ambiente e em:")
        for p in _candidatos_env():
            print("  " + p)
        print("Defina PCM_PROG_DIR para a pasta '09. Programação Semanal' ou GITHUB_TOKEN.")
        return 1
    _TOK_ATUAL[0] = tok
    url = f"https://x-access-token:{tok}@github.com/{OWNER_REPO}.git"

    if so:
        git("add", "--", *so)
        pend = git("diff", "--cached", "--name-only")
    else:
        git("add", "-A")
        pend = git("status", "--porcelain")
    if pend:
        git("-c", "user.name=PCM Grid Co.",
            "-c", "user.email=fabricio.barreto@gridco.com.br",
            "commit", "-m", msg)
        print("commit: " + git("log", "--oneline", "-1"))
    else:
        print("nada a commitar — só sincronizando")

    # o robô pode ter commitado nesse meio-tempo: rebase antes do push.
    # Identidade explícita: o rebase também cria commits, e sem user.name
    # configurado ele morre com 128 (aconteceu na primeira execução).
    git("config", "user.name", "PCM Grid Co.")
    git("config", "user.email", "fabricio.barreto@gridco.com.br")
    git("fetch", url, "main")
    # com --so sobram alterações locais fora do commit; --autostash as guarda e
    # devolve, senão o rebase recusa a árvore suja
    git("rebase", *(["--autostash"] if so else []), "FETCH_HEAD")
    git("push", url, "HEAD:main")
    print("push OK -> " + git("log", "--oneline", "-1"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
