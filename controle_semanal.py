# -*- coding: utf-8 -*-
"""PCM - Controle Semanal (Excel vivo).
Gera/atualiza PCM_Controle_Semanal_GridCo.xlsx na pasta
"...\\9. Reuniões\\0. Grid Interno\\0. PCM - Controle Semanal" com dados
frescos da nuvem, PRESERVANDO a coluna "Observações do time" preenchida na
versao anterior (casamento por OS/usina/tarefa).

Regras: OS em Finalizados OU Verificação = concluida (fora das pendencias);
usinas de teste fora; Responsavel = designado da OS no Fracttal
(resp_os da Programacao; fallback BD da API); Gestor de Contrato = 'responsavel'
da nuvem; Supervisor = RESPONSAVEL O&M da AUXILIAR, casado pela usina (03/12/2026).
"""
import datetime as dt, io, json, os, re, urllib.request
from collections import defaultdict
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

BASE = os.path.dirname(os.path.abspath(__file__))
URL = 'https://fillipefigueiro-source.github.io/gridco-pcm-data/'
DEST_DIR = (r'C:\Users\Fabricio Barreto\OneDrive - GRID CO\Shortcuts'
            r'\GRID CO_ - 4. O&M\11.Pré-Operação\Modelo pasta - PCM'
            r'\00_PCM 52 Semanas\0. PCM - Controle Semanal')
DEST = os.path.join(DEST_DIR, 'PCM_Controle_Semanal_GridCo.xlsx')
FECH = ('finalizados', 'finalizado', 'verificação', 'verificacao')
OBS_COL = 'Observações do time'


def baixar(nome):
    dst = os.path.join(BASE, '_auto_' + nome)
    urllib.request.urlretrieve(URL + nome, dst)
    return json.load(io.open(dst, encoding='utf-8'))


g = baixar('gestao_pcm.json')
b = baixar('banco_dados.json')
import filtro_campo
filtro_campo.aplicar(g, b)
AGORA = dt.datetime.now()
base_sem = AGORA + dt.timedelta(days=2)
seg = base_sem - dt.timedelta(days=base_sem.weekday())
ano, ww, _ = seg.isocalendar()
WTAG = '%d-W%02d' % (ano, ww)

T = [t for t in g['tarefas'] if 'teste' not in str(t.get('usina', '')).lower()]
AB = [t for t in T if t.get('aberta')
      and str(t.get('osStatus', '')).strip().lower() not in FECH]
sem = next((s for s in b.get('semanas', []) if s.get('week') == WTAG), None)
# só o PLANO: linhas "fora do plano" (corretivas, religamentos etc. executados sem estar
# na planilha) não são planejadas. Preventivas já chegam como plano (16/11/2026).
rows = [r for r in (sem or {}).get('rows', [])
        if 'teste' not in str(r.get('usina', '')).lower() and not r.get('foraDoPlano')]

# ── responsavel da OS: programacao (todas as semanas) + BD da API ────
RESP = {}
for s_ in b.get('semanas', []):
    for r in s_.get('rows', []):
        ro = ' '.join(str(r.get('resp_os') or '').split())
        if ro:
            RESP.setdefault(str(r.get('os_id')), ro)
try:
    import fonte_bd_api as F
    _df = F.df_semanal(ttl_min=720)[['OSs ID', 'Responsável']].dropna()
    for _r in _df.to_dict('records'):
        RESP.setdefault(str(_r['OSs ID']), ' '.join(str(_r['Responsável']).split()))
except Exception as e:
    print('AVISO: fallback BD API indisponivel (%s); usando so a Programacao' % e)


def resp_de(os_):
    return RESP.get(str(os_), '')


# ── Gestor de Contrato x Supervisor da usina (03/12/2026, Fabrício) ──
# Toda aba mostra os dois: Gestor de Contrato = 'responsavel' da nuvem (a
# gestao_pcm.json lê o Gestor da AUXILIAR desde 09/10) e Supervisor = coluna
# RESPONSÁVEL O&M da AUXILIAR, casada pela usina. AUXILIAR: a da pasta de
# dados (PCM_PROG_DIR, a mais fresca) ou, sem ela, a cópia sanitizada do repo.
from gerar_gestao_pcm_json import _norm, _strip_uf, _variantes_usina
SUP_IDX = {}


def _carrega_sup():
    cands = []
    if os.environ.get('PCM_PROG_DIR'):
        cands.append(os.path.join(os.environ['PCM_PROG_DIR'], 'AUXILIAR - FABRICIO.xlsx'))
    cands += [os.path.join(BASE, 'AUXILIAR_gestao.xlsx'),
              os.path.join(BASE, 'AUXILIAR - FABRICIO.xlsx')]
    for c in cands:
        if not os.path.exists(c):
            continue
        try:
            wb_ = openpyxl.load_workbook(c, read_only=True, data_only=True)
            ws_ = wb_['Operacoes_1'] if 'Operacoes_1' in wb_.sheetnames else wb_.worksheets[0]
            it = ws_.iter_rows(values_only=True)
            cab = [_norm(x) for x in (next(it, None) or [])]
            if 'responsavel o&m' not in cab:
                wb_.close()
                continue
            iu, ir = cab.index('ufv'), cab.index('responsavel o&m')
            ig = cab.index('gestor de contrato') if 'gestor de contrato' in cab else None
            ic = cab.index('cliente') if 'cliente' in cab else None
            io_ = cab.index('operacao') if 'operacao' in cab else None
            for r in it:
                ufv = r[iu] if iu < len(r) else None
                sup = ' '.join(str(r[ir] or '').split()) if ir < len(r) else ''
                if not ufv or not sup:
                    continue
                ks = {_norm(ufv), _strip_uf(_norm(ufv))}
                if ic is not None and io_ is not None and r[ic] and r[io_]:
                    ks |= {_norm('%s - %s' % (r[ic], r[io_])),
                           _strip_uf(_norm('%s - %s' % (r[ic], r[io_])))}
                m = re.search(r'(.*?)(\d)00\s*$', _strip_uf(_norm(ufv)))
                if m:
                    ks.add('%s %s' % (m.group(1).strip(), m.group(2)))
                for k in ks:
                    if k:
                        SUP_IDX.setdefault(k, (sup, ' '.join(str(r[ig] or '').split())
                                               if ig is not None and ig < len(r) else ''))
            wb_.close()
            print('supervisor da usina: %d chaves de %s' % (len(SUP_IDX), os.path.basename(c)))
            return
        except Exception as e:
            print('AVISO: nao li supervisor em %s (%s)' % (c, e))
    print('AVISO: AUXILIAR sem RESPONSÁVEL O&M; coluna Supervisor ficará vazia')


_carrega_sup()
_SUP_CACHE = {}
# nome no Fracttal -> nome na BD_Operacoes (03/12/2026: sem isto ficavam sem supervisor)
from gerar_gestao_pcm_json import SUP_ALIAS as _SUP_ALIAS, SUP_PREFIXO  # tabela única (07/12/2026)


def _aux_de(usina):
    u = str(usina or '')
    if u not in _SUP_CACHE:
        ks = _variantes_usina(u.replace('Utragaz', 'Ultragaz'))
        ks |= {v + k[len(p_):] for k in list(ks) for p_, v in SUP_PREFIXO.items() if k.startswith(p_)}
        ks |= {_SUP_ALIAS[k] for k in ks if k in _SUP_ALIAS}
        # chave mais específica primeiro ('x - usina 1' antes de 'x - usina')
        _SUP_CACHE[u] = next((SUP_IDX[k] for k in sorted(ks, key=len, reverse=True)
                              if k in SUP_IDX), ('', ''))
    return _SUP_CACHE[u]


def sup_de(usina):
    return _aux_de(usina)[0]


# Gestor "TBD"/vazio na nuvem (usina com nome diferente do cadastro): completa
# com o Gestor de Contrato da AUXILIAR, pelos mesmos apelidos.
for _t in list(g.get('tarefas', [])) + [r for s_ in b.get('semanas', []) for r in s_.get('rows', [])]:
    if str(_t.get('responsavel') or '').strip().upper() in ('', 'TBD'):
        _gx = _aux_de(_t.get('usina'))[1]
        if _gx and _gx.upper() != 'TBD':
            _t['responsavel'] = _gx


def curta(u):
    m = re.match(r'^[^-]+?\s*-\s*(.+?)\s*-\s*[A-Za-z]{2}\s*$', ' '.join(str(u).split()))
    return (m.group(1) if m else str(u)).strip()


def cli(u):
    return str(u).split(' - ')[0].strip().replace('Utragaz', 'Ultragaz')


def reg(c):
    m = re.match(r'^([A-Z]{2})\b', str(c).strip())
    return m.group(1) if m else 'Outros'


# ── padrão de colunas (18/12/2026, Fabrício: opção B) ────────────────
# Toda aba de lista segue: Dias · OS · Cliente · Usina · Cluster · detalhe · quantidades
# (Tarefas · Concluídas · Pendentes · %) · Gestor de Contrato · Supervisor · Responsável ·
# observações. Aba sem dias/OS começa no bloco seguinte. As chaves das observações do time
# NÃO mudam (seguem usando cli()/curta()), para nada do que o time escreveu se perder.
CLI_CANON = {'greenyellow': 'GreenYellow', 'renogrid': 'RenoGrid', 'semp': 'SEMP',
             'utragaz': 'Ultragaz'}


def cliente(u):
    """Cliente com grafia padrão, só para exibir."""
    c = cli(u)
    return CLI_CANON.get(c.lower(), c)


CLU = {}
for _t in T:
    if _t.get('cluster'):
        CLU.setdefault(curta(_t['usina']), str(_t['cluster']))


def clu(u):
    return CLU.get(curta(u), '')


DIAS_OS = defaultdict(int)
for _t in AB:
    DIAS_OS[str(_t['os'])] = max(DIAS_OS[str(_t['os'])], _t.get('dias') or 0)


rxA, rxS = re.compile(r'\bMPA\b', re.I), re.compile(r'\bMPS\b', re.I)
is_ho = lambda t: 'handover' in (str(t.get('tipo', '')) + str(t.get('tarefa', ''))).lower()
is_corr = lambda t: 'corretiva' in str(t.get('tipo', '')).lower()
is_mpas = lambda t: bool(rxA.search(str(t.get('tarefa', '')) + str(t.get('tipo', '')))
                         or rxS.search(str(t.get('tarefa', '')) + str(t.get('tipo', ''))))
is_rel = lambda t: 'religamento' in str(t.get('tipo', '')).lower()

# ── observacoes antigas (preservar) ──────────────────────────────────
OBS_OLD = {}
if os.path.exists(DEST):
    try:
        old = openpyxl.load_workbook(DEST, read_only=True, data_only=True)
        for sh in old.sheetnames:
            ws = old[sh]
            # cabecalho na linha 1 (abas comuns) ou abaixo de um bloco de resumo
            # (Plano de Acao Drone): procura nas 15 primeiras linhas
            h_lin, head = None, None
            for n_, rr in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), 1):
                if rr and OBS_COL in rr and '_chave' in rr:
                    h_lin, head = n_, list(rr)
                    break
            if not head:
                continue
            i_obs, i_key = head.index(OBS_COL), head.index('_chave')
            d = {}
            for rr in ws.iter_rows(min_row=h_lin + 1, values_only=True):
                if len(rr) > max(i_obs, i_key) and rr[i_key] and rr[i_obs]:
                    d[str(rr[i_key])] = str(rr[i_obs])
            OBS_OLD[sh] = d
        old.close()
        print('observacoes preservadas:', {k: len(v) for k, v in OBS_OLD.items() if v})
    except Exception as e:
        print('AVISO: nao li observacoes antigas (%s)' % e)

NAVY, AMAR = '1C1F3B', 'FFF2CC'
wb = openpyxl.Workbook()
thin = Border(bottom=Side(style='thin', color='E3E3EA'))


def aba(nome, cab, linhas, larguras, chaves=None, ocultas=()):
    """chaves = lista (mesma ordem de linhas) p/ casar observacoes antigas.
    ocultas = nomes de colunas auxiliares que ficam escondidas."""
    ws = wb.create_sheet(nome)
    obs = chaves is not None
    cab2 = list(cab) + ([OBS_COL, '_chave'] if obs else [])
    larg2 = list(larguras) + ([48, 2] if obs else [])
    for j, h in enumerate(cab2, 1):
        c = ws.cell(1, j, h)
        c.font = Font(bold=True, color='FFFFFF', size=10)
        c.fill = PatternFill('solid', fgColor=NAVY)
    antigas = OBS_OLD.get(nome, {})
    for i, ln in enumerate(linhas, 2):
        for j, v in enumerate(ln, 1):
            c = ws.cell(i, j, v)
            c.border = thin
            c.alignment = Alignment(vertical='top', wrap_text=(larg2[j - 1] >= 40))
        if obs:
            k = str(chaves[i - 2])
            oc = ws.cell(i, len(cab) + 1, antigas.get(k, ''))
            oc.fill = PatternFill('solid', fgColor=AMAR)
            oc.alignment = Alignment(vertical='top', wrap_text=True)
            kc = ws.cell(i, len(cab) + 2, k)
            kc.font = Font(size=6, color='CCCCCC')
    for j, w in enumerate(larg2, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    if obs:
        ws.column_dimensions[get_column_letter(len(cab2))].hidden = True
    for h in ocultas:
        ws.column_dimensions[get_column_letter(cab2.index(h) + 1)].hidden = True
    ws.freeze_panes = 'A2'
    # tabela do Excel com linhas zebradas
    nome_tab = 'tb_' + re.sub(r'[^A-Za-z0-9]', '', nome)
    ref = 'A1:%s%d' % (get_column_letter(len(cab2)), max(len(linhas) + 1, 2))
    tab = Table(displayName=nome_tab, ref=ref)
    tab.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showFirstColumn=False,
                                        showLastColumn=False, showRowStripes=True,
                                        showColumnStripes=False)
    ws.add_table(tab)


# ── Resumo ───────────────────────────────────────────────────────────
ws = wb.active
ws.title = 'Resumo'
ws['A1'] = 'PCM · Controle Semanal · Semana %d (%s a %s)' % (
    ww, seg.strftime('%d/%m'), (seg + dt.timedelta(days=4)).strftime('%d/%m'))
ws['A1'].font = Font(bold=True, size=14, color=NAVY)
ws['A2'] = ('Atualizado em %s · fontes da nuvem (gestão de %s) · as observações do '
            'time são preservadas a cada atualização'
            % (AGORA.strftime('%d/%m/%Y %H:%M'), str(g.get('geradoEm', ''))[:16].replace('T', ' ')))
ws['A2'].font = Font(size=10, color='6B6880')
# destaque: data e hora da última atualização (pedido do PCM em 27/11/2026)
ws['A3'] = 'Última atualização: %s às %s' % (AGORA.strftime('%d/%m/%Y'), AGORA.strftime('%H:%M'))
ws['A3'].font = Font(bold=True, size=13, color=NAVY)
ws['A3'].fill = PatternFill('solid', fgColor='EAF5C9')
ws.row_dimensions[3].height = 22
kpis = [
    ('Tarefas na programação da semana', len(rows)),
    ('Corretivas abertas (OS pendentes)', len({t['os'] for t in AB if is_corr(t)})),
    ('Tarefas atrasadas há mais de 35 dias', sum(1 for t in AB if (t.get('dias') or 0) > 35)),
    ('Tarefas de MPA/MPS atrasadas', sum(1 for t in AB if is_mpas(t) and (t.get('dias') or 0) > 0)),
    ('Religamentos em aberto', sum(1 for t in AB if is_rel(t))),
]
for i, (k, v) in enumerate(kpis, 4):
    ws.cell(i, 1, k).font = Font(size=11)
    ws.cell(i, 2, v).font = Font(bold=True, size=12, color=NAVY)
regras = [
    'Regras: OS em Finalizados ou Verificação = concluída · tarefas de OS finalizada não contam · '
    'usinas de teste fora.',
    'Responsável = designado da OS no Fracttal · Gestor de Contrato = gestor do contrato da usina · '
    'Supervisor = Responsável O&M da usina (cadastro da BD_Operacoes / AUXILIAR).',
    'Handovers: mesma régua da MPM (todas as tarefas da OS de handover, histórico inclusive; em andamento primeiro, depois fechadas com pendência, concluídos por último).',
    'MPM mensal: conta cada TAREFA. Se a OS foi fechada com tarefa não executada, a tarefa continua pendente no mês dela (histórico); OS com * = tem tarefa não executada.',
    'Padrão das colunas: Dias · OS · Cliente · Usina · Cluster · detalhe · Tarefas · Concluídas · Pendentes · % · '
    'Gestor de Contrato · Supervisor · Responsável · observações. Dias = da tarefa aberta mais antiga. '
    'Nas abas por usina, Responsável = o da OS com mais tarefas abertas (na matriz MPM, o das OS do mês mais recente).',
    'Preencham só a coluna amarela "%s"; o resto é regravado a cada atualização (diária, 6h, e sexta 12h).' % OBS_COL,
]
for i, r in enumerate(regras, 11):
    ws.cell(i, 1, r).font = Font(size=10, color='55526a')
ws.column_dimensions['A'].width = 115
ws.column_dimensions['B'].width = 12

# ── Plano por tipo / Supervisor x Dia / Responsavel x Dia (HH) ───────
def grupo_b(r):
    t = (str(r.get('tipo', '')) + ' ' + str(r.get('tarefa', ''))).lower()
    if 'handover' in t:
        return 'Handover'
    if re.search(r'\bmpa\b', t):
        return 'MPA'
    if re.search(r'\bmps\b', t):
        return 'MPS'
    if 'corretiva' in t:
        return 'Corretivas'
    if 'zeladoria' in t:
        return 'Zeladoria'
    if 'religamento' in t:
        return 'Religamentos'
    if 'administrativa' in t:
        return 'Administrativas'
    return 'Preventivas (MPM e inspeções)'


DIAS = ['Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira', 'Sexta-feira']
PL = defaultdict(int)
SUP = defaultdict(lambda: defaultdict(float))
RSP = defaultdict(lambda: defaultdict(float))
# Gestor/Supervisor de cada responsável: os da semana, do mais frequente para o menos
RSP_GS = defaultdict(lambda: (defaultdict(int), defaultdict(int)))


def _por_freq(cont):
    return ', '.join(k for k, _ in sorted(cont.items(), key=lambda kv: (-kv[1], kv[0])))


for r in rows:
    PL[grupo_b(r)] += 1
    d = r.get('dia')
    hh = float(r.get('duracao') or 0)
    s_ = (r.get('responsavel') or 'Sem gestor', sup_de(r.get('usina')) or 'Sem supervisor')
    SUP[s_][d] += 1
    SUP[s_]['tot'] += 1
    ro = ' '.join(str(r.get('resp_os') or '').split()) or 'Sem responsável'
    RSP_GS[ro][0][s_[0]] += 1
    RSP_GS[ro][1][s_[1]] += 1
    RSP[ro][d] += 1
    RSP[ro]['tot'] += 1
    RSP[ro]['hh_' + str(d)] += hh
    RSP[ro]['hh_tot'] += hh
aba('Plano por tipo', ['Tipo', 'Tarefas'],
    sorted(PL.items(), key=lambda kv: -kv[1]), [34, 10])
aba('Supervisor x Dia', ['Gestor de Contrato', 'Supervisor', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Total'],
    [list(s) + [int(d.get(x, 0)) for x in DIAS] + [int(d['tot'])]
     for s, d in sorted(SUP.items(), key=lambda kv: (kv[0][0], -kv[1]['tot']))],
    [22, 22, 7, 7, 7, 7, 7, 9])
aba('Responsável x Dia (HH)',
    ['Gestor de Contrato', 'Supervisor', 'Responsável', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Total',
     'HH Seg', 'HH Ter', 'HH Qua', 'HH Qui', 'HH Sex', 'HH Total'],
    [[_por_freq(RSP_GS[s][0]), _por_freq(RSP_GS[s][1]), s]
     + [int(d.get(x, 0)) for x in DIAS] + [int(d['tot'])]
     + [round(d.get('hh_' + x, 0), 1) for x in DIAS] + [round(d.get('hh_tot', 0), 1)]
     for s, d in sorted(RSP.items(), key=lambda kv: -kv[1]['tot'])],
    [22, 24, 26, 6, 6, 6, 6, 6, 8, 8, 8, 8, 8, 8, 9])

# ── Usinas atencao ───────────────────────────────────────────────────
UR = defaultdict(lambda: dict(n=0, corr=set(), dias=0, oss=defaultdict(int), sup=''))
for t in AB:
    e = UR[t['usina']]
    e['n'] += 1
    e['dias'] = max(e['dias'], t.get('dias') or 0)
    e['oss'][t['os']] += 1
    e['sup'] = t.get('responsavel') or ''
    if is_corr(t):
        e['corr'].add(t['os'])
rk = sorted(UR.items(), key=lambda kv: -kv[1]['n'])[:30]
aba('Usinas atenção',
    ['#', 'Dias', 'Cliente', 'Usina', 'Cluster', 'Pendentes', 'Corretivas (OS)',
     'Gestor de Contrato', 'Supervisor', 'Responsável'],
    [[i, e['dias'], cliente(u), curta(u), clu(u), e['n'], len(e['corr']),
      e['sup'], sup_de(u), resp_de(max(e['oss'], key=e['oss'].get))]
     for i, (u, e) in enumerate(rk, 1)],
    [5, 7, 13, 28, 14, 11, 14, 18, 18, 24],
    chaves=[curta(u) + '|' + cli(u) for u, _ in rk])

# ── Rolagens ─────────────────────────────────────────────────────────
porv = {}
for r in rows:
    o = str(r.get('os_id'))
    v = int(r.get('vezes') or 1)
    if o not in porv or v > porv[o]['v']:
        porv[o] = dict(v=v, u=r.get('usina', ''), t=r.get('tarefa', ''), tp=str(r.get('tipo', '')), sup=r.get('responsavel') or '')
rl = sorted(porv.items(), key=lambda kv: -kv[1]['v'])[:15]
aba('Rolagens top 15', ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster', 'Tipo', 'Tarefa', 'Rolagens',
                         'Gestor de Contrato', 'Supervisor', 'Responsável'],
    [[DIAS_OS.get(o, 0), o, cliente(e['u']), curta(e['u']), clu(e['u']), e['tp'], e['t'], e['v'],
      e['sup'], sup_de(e['u']), resp_de(o)] for o, e in rl],
    [7, 9, 13, 24, 14, 16, 50, 10, 18, 18, 22], chaves=[o for o, _ in rl])

# ── Atrasadas +35d por OS ────────────────────────────────────────────
tot_os = defaultdict(int)
for t in T:
    tot_os[t['os']] += 1
O35 = defaultdict(lambda: dict(n=0, dias=0, u='', obs='', etq='', ts=set(), sup=''))
for t in AB:
    if (t.get('dias') or 0) > 35:
        e = O35[t['os']]
        e['n'] += 1
        d = t.get('dias') or 0
        if d >= e['dias']:
            e['dias'] = d
            e['obs'] = str(t.get('obs') or '')
            e['etq'] = ', '.join(t.get('etiquetas') or [])
        e['u'] = t['usina']
        e['sup'] = t.get('responsavel') or ''
        e['ts'].add(str(t.get('tarefa', ''))[:40])
o35 = sorted(O35.items(), key=lambda kv: -kv[1]['dias'])
aba('Atrasadas +35d (por OS)',
    ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster', 'Etiqueta', 'Tarefa(s)', 'Tarefas',
     'Pendentes', 'Gestor de Contrato', 'Supervisor', 'Responsável', 'Observação no Fracttal'],
    [[e['dias'], o, cliente(e['u']), curta(e['u']), clu(e['u']), e['etq'],
      ' · '.join(sorted(e['ts'])[:4]), tot_os[o], e['n'],
      e['sup'], sup_de(e['u']), resp_de(o), ' '.join(e['obs'].split())[:250]]
     for o, e in o35],
    [7, 9, 13, 24, 14, 16, 46, 9, 11, 18, 18, 22, 58], chaves=[o for o, _ in o35])

# ── Religamentos ─────────────────────────────────────────────────────
RL = defaultdict(lambda: dict(n=0, dias=0, u='', tp='', sup=''))
for t in AB:
    if is_rel(t):
        e = RL[t['os']]
        e['n'] += 1
        e['dias'] = max(e['dias'], t.get('dias') or 0)
        e['u'] = t['usina']
        e['tp'] = str(t.get('tipo', ''))
        e['sup'] = t.get('responsavel') or ''
rls = sorted(RL.items(), key=lambda kv: -kv[1]['dias'])
aba('Religamentos', ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster',
                     'Gestor de Contrato', 'Supervisor', 'Responsável'],
    [[e['dias'], o, cliente(e['u']), curta(e['u']), clu(e['u']), e['sup'], sup_de(e['u']), resp_de(o)]
     for o, e in rls],
    [7, 9, 13, 28, 14, 18, 18, 22], chaves=[o for o, _ in rls])

# ── MPAS por usina ───────────────────────────────────────────────────
MU = defaultdict(lambda: dict(n=0, dias=0, oss=defaultdict(int), tipos=set(), sup=''))
for t in AB:
    if is_mpas(t) and (t.get('dias') or 0) > 0:
        e = MU[t['usina']]
        e['n'] += 1
        e['dias'] = max(e['dias'], t.get('dias') or 0)
        e['oss'][t['os']] += 1
        e['sup'] = t.get('responsavel') or ''
        e['tipos'].add('MPS' if rxS.search(str(t.get('tarefa', '')) + str(t.get('tipo', ''))) else 'MPA')
mus = sorted(MU.items(), key=lambda kv: -kv[1]['dias'])
aba('MPAS atrasadas (usina)',
    ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster', 'Tipo', 'Pendentes',
     'Gestor de Contrato', 'Supervisor', 'Responsável'],
    [[e['dias'], ', '.join(sorted(e['oss'])), cliente(u), curta(u), clu(u),
      '/'.join(sorted(e['tipos'])), e['n'], e['sup'], sup_de(u),
      resp_de(max(e['oss'], key=e['oss'].get))]
     for u, e in mus],
    [7, 20, 13, 28, 14, 10, 11, 18, 18, 22], chaves=[curta(u) for u, _ in mus])

def resps(oss, prim=()):
    """Responsáveis distintos das OS (as de prim primeiro)."""
    out = []
    for o in sorted((o for o in oss if o), key=lambda o: (o not in prim, o)):
        r_ = resp_de(o)
        if r_ and r_ not in out:
            out.append(r_)
    return ', '.join(out)


# ── Handovers ────────────────────────────────────────────────────────
# 14/12/2026 (Fabrício): igual à MPM mensal. Conta TODAS as tarefas das OS de handover
# (histórico inclusive); tarefa não executada em OS fechada continua pendente.
HU = defaultdict(lambda: dict(n=0, ok=0, atr=0, dias=0, oss=set(), os_ab=set(), os_viva=set(),
                              st=set(), cri='', sup=''))
for t in T:
    if not is_ho(t):
        continue
    e = HU[t['usina']]
    o = str(t.get('os') or '').strip()
    e['n'] += 1
    e['oss'].add(o)
    st = str(t.get('osStatus', '')).strip()
    e['st'].add(st)
    if st.lower() not in FECH:
        e['os_viva'].add(o)
    if not t.get('aberta'):
        e['ok'] += 1
    else:
        e['os_ab'].add(o)
        if st.lower() not in FECH:
            if t.get('atrasado'):
                e['atr'] += 1
            e['dias'] = max(e['dias'], t.get('dias') or 0)
    c = str(t.get('criacao') or '')[:10]
    if c and (not e['cri'] or c < e['cri']):
        e['cri'] = c
    e['sup'] = t.get('responsavel') or e['sup']


def ho_sit(e):
    if e['os_viva']:
        return 'Em andamento'
    return 'Fechada com pendência' if e['ok'] < e['n'] else 'Concluído'


ORD_SIT = {'Em andamento': 0, 'Fechada com pendência': 1, 'Concluído': 2}
hus = sorted(HU.items(), key=lambda kv: (ORD_SIT[ho_sit(kv[1])],
                                         kv[1]['ok'] / kv[1]['n'] if kv[1]['n'] else 1,
                                         -kv[1]['dias']))


def ho_os(e):
    _os = sorted((o for o in e['oss'] if o), key=lambda o: (o not in e['os_ab'], o))
    return ', '.join(o + ('*' if o in e['os_ab'] else '') for o in _os)


def ddmm(d):
    return '%s/%s/%s' % (d[8:10], d[5:7], d[:4]) if len(d) == 10 else ''


aba('Handovers',
    ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster', 'Situação', 'Aberta em', 'Tarefas',
     'Concluídas', 'Pendentes', '%', 'Atrasadas',
     'Gestor de Contrato', 'Supervisor', 'Responsável'],
    [[e['dias'], ho_os(e), cliente(u), curta(u), clu(u), ho_sit(e), ddmm(e['cri']),
      e['n'], e['ok'], e['n'] - e['ok'],
      round(100.0 * e['ok'] / e['n']) if e['n'] else 0, e['atr'],
      e['sup'], sup_de(u), resps(e['oss'], e['os_ab'])]
     for u, e in hus],
    [7, 16, 13, 28, 14, 20, 11, 9, 11, 10, 7, 10, 18, 18, 22], chaves=[curta(u) for u, _ in hus])

# ── Backlog detalhado ────────────────────────────────────────────────
det, chaves = [], []
for t in AB:
    if not t.get('atrasado'):
        continue
    det.append([t.get('dias') or 0, str(t['os']), cliente(t['usina']), curta(t['usina']),
                str(t.get('cluster') or ''), reg(t.get('cluster', '')),
                str(t.get('tipo', '')), str(t.get('tarefa', ''))[:90],
                t.get('responsavel') or '', sup_de(t['usina']), resp_de(t['os'])])
# ordem de leitura: Região, Cluster e, dentro do cluster, os mais atrasados primeiro
ordem = sorted(range(len(det)), key=lambda i: (det[i][5], det[i][4], -det[i][0]))
det = [det[i] for i in ordem]
chaves = [d[1] + '|' + d[7][:50] for d in det]
aba('Backlog detalhado',
    ['Dias', 'OS', 'Cliente', 'Usina', 'Cluster', 'Região', 'Tipo', 'Tarefa',
     'Gestor de Contrato', 'Supervisor', 'Responsável'],
    det, [7, 9, 13, 24, 14, 8, 18, 56, 18, 18, 22], chaves=chaves)

# ── MPM mes a mes (jan ate o mes corrente) ───────────────────────────
rxM = re.compile(r'\bMPM\b|preventiva mensal', re.I)
MESES_N = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']


def mes_de(t):
    for k in ('dataProg', 'dataFinal', 'dataInicio'):
        v = str(t.get(k) or '')
        if v[:4] == '2026':
            try:
                return int(v[5:7])
            except ValueError:
                pass
    return None


def concluida(t):
    # 08/12/2026 (Fabrício): conta a TAREFA. OS fechada (Finalizados/Verificação) com
    # tarefa não executada continua pendente no mês dela, para guardar o histórico.
    return not t.get('aberta')



MPM = defaultdict(lambda: defaultdict(lambda: dict(n=0, ok=0, cli='', clu='', sup='', os=set(), os_ab=set())))
for t in T:
    txt = str(t.get('tarefa', '')) + ' ' + str(t.get('tipo', ''))
    if not rxM.search(txt) or 'spare' in txt.lower():
        continue
    m = mes_de(t)
    if not m or m > AGORA.month:
        continue
    e = MPM[m][t['usina']]
    e['n'] += 1
    e['os'].add(str(t.get('os') or '').strip())
    if concluida(t):
        e['ok'] += 1
    else:
        e['os_ab'].add(str(t.get('os') or '').strip())
    e['cli'] = cli(t['usina'])
    e['clu'] = str(t.get('cluster') or '')
    e['sup'] = t.get('responsavel') or ''

res_rows = []
for m in sorted(MPM):
    us = MPM[m]
    n = sum(e['n'] for e in us.values())
    ok = sum(e['ok'] for e in us.values())
    cem = sum(1 for e in us.values() if e['ok'] >= e['n'])
    res_rows.append([MESES_N[m - 1], n, ok, round(100.0 * ok / n) if n else 0,
                     len(us), cem, len(us) - cem])
aba('MPM mensal (resumo)',
    ['Mês', 'Tarefas MPM', 'Concluídas', 'Aderência %', 'Usinas com MPM',
     'Usinas 100%', 'Usinas pendentes'],
    res_rows, [8, 12, 12, 12, 14, 12, 14])

usi_rows, usi_keys = [], []
for m in sorted(MPM):
    for u, e in sorted(MPM[m].items(), key=lambda kv: kv[1]['ok'] / kv[1]['n'] if kv[1]['n'] else 1):
        # OS da MPM no mês; as que ainda têm tarefa pendente vêm primeiro e marcadas com *
        _os = sorted(o for o in e['os'] if o)
        _os_txt = ', '.join(sorted(_os, key=lambda o: (o not in e['os_ab'], o)))
        _os_txt = ', '.join(o + ('*' if o in e['os_ab'] else '') for o in _os_txt.split(', ')) if _os_txt else ''
        usi_rows.append([MESES_N[m - 1], _os_txt, cliente(u), curta(u), e['clu'],
                         e['n'], e['ok'], e['n'] - e['ok'],
                         round(100.0 * e['ok'] / e['n']) if e['n'] else 0,
                         e['sup'], sup_de(u), resps(e['os'], e['os_ab']), m])
        usi_keys.append('%02d|%s' % (m, curta(u)))
aba('MPM mensal (usina)',
    ['Mês', 'OS', 'Cliente', 'Usina', 'Cluster', 'Tarefas', 'Concluídas', 'Pendentes', '%',
     'Gestor de Contrato', 'Supervisor', 'Responsável', 'Nº mês'],
    usi_rows, [7, 18, 13, 26, 14, 9, 11, 10, 7, 18, 18, 24, 7], chaves=usi_keys,
    ocultas=('Nº mês',))

# ── MPM matriz usina x mes: % (feitas/total) ─────────────────────────
meses_ativos = sorted(MPM)
POR_US = defaultdict(dict)
for m in meses_ativos:
    for u, e in MPM[m].items():
        POR_US[u][m] = e
mat_rows, mat_keys = [], []
for u in sorted(POR_US, key=lambda u: (next(iter(POR_US[u].values()))['clu'], u)):
    ms = POR_US[u]
    qq = next(iter(ms.values()))
    ult = ms[max(ms)]  # Responsável = das OS do mês mais recente
    linha = [cliente(u), curta(u), qq['clu']]
    for m in meses_ativos:
        e = ms.get(m)
        linha.append('%d%% (%d/%d)' % (round(100.0 * e['ok'] / e['n']), e['ok'], e['n'])
                     if e and e['n'] else '-')
    linha += [qq['sup'], sup_de(u), resps(ult['os'], ult['os_ab'])]
    mat_rows.append(linha)
    mat_keys.append(curta(u))
aba('MPM % usina x mês',
    ['Cliente', 'Usina', 'Cluster'] + [MESES_N[m - 1] for m in meses_ativos]
    + ['Gestor de Contrato', 'Supervisor', 'Responsável'],
    mat_rows, [13, 26, 14] + [12] * len(meses_ativos) + [18, 18, 24], chaves=mat_keys)

# ── Plano de Acao Drone (termografia pos-MPA; le planilhas locais) ───
try:
    import plano_drone
    print('Plano de Ação Drone:', plano_drone.montar_aba(
        wb, g, OBS_OLD.get(plano_drone.NOME, {}), OBS_COL))
except Exception as e:
    print('AVISO: aba Plano de Ação Drone nao gerada (%s: %s)' % (type(e).__name__, e))
    if 'Plano de Ação Drone' in wb.sheetnames:
        del wb['Plano de Ação Drone']

os.makedirs(DEST_DIR, exist_ok=True)
import time
for tent in range(6):
    try:
        wb.save(DEST)
        print('ok ->', DEST)
        break
    except PermissionError:
        if tent == 5:
            alt = DEST.replace('.xlsx', '_%s.xlsx' % AGORA.strftime('%H%M'))
            wb.save(alt)
            print('arquivo aberto/bloqueado; salvo como', alt)
        else:
            time.sleep(10)
print('abas:', wb.sheetnames)
