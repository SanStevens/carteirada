"""Pacote do imposto de um ano, para baixar de uma vez: planilhas (CSV que abre no Excel) e um relatório para imprimir.

Não é o arquivo que o programa da Receita importa: aquele formato (.DEC) é fechado e só o próprio programa gera.
O pacote traz, ficha por ficha, o que a pessoa copia para a declaração, mais o mês a mês da renda variável e os DARFs.
"""
from __future__ import annotations

import csv
import html
import io
import zipfile
from datetime import datetime


def _n(v, casas: int = 2) -> str:
    """Número no formato brasileiro, para o Excel em português ler como número."""
    if v is None or v == "":
        return ""
    try:
        return f"{float(v):.{casas}f}".replace(".", ",")
    except (TypeError, ValueError):
        return str(v)


def _brl(v) -> str:
    try:
        s = f"{float(v or 0):,.2f}"
    except (TypeError, ValueError):
        return "—"
    return "R$ " + s.replace(",", "@").replace(".", ",").replace("@", ".")


def _data(d: str | None) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[0:4]}" if d and len(d) >= 10 else ""


def _csv(cabecalho: list[str], linhas: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(cabecalho)
    w.writerows(linhas)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")   # BOM: o Excel reconhece os acentos


MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _mes(m: str) -> str:
    return f"{MESES[int(m[5:7]) - 1]} de {m[:4]}"


def montar_pacote(ano: int) -> tuple[bytes, str]:
    """Devolve (zip em bytes, nome do arquivo)."""
    from imposto import apurar, declaracao
    ap, dec = apurar(ano), declaracao(ano)
    arquivos: dict[str, bytes] = {}
    avisos = []
    for origem in (ap, dec):
        for a in (origem or {}).get("avisos") or []:
            if a not in avisos:
                avisos.append(a)

    bens = (dec or {}).get("bens_e_direitos") or []
    arquivos["1-bens-e-direitos.csv"] = _csv(
        ["Papel", "Grupo", "Código", "Nome do código", "CNPJ", "Discriminação", f"Situação em 31/12/{ano - 1}", f"Situação em 31/12/{ano}"],
        [[b.get("ticker"), b.get("grupo") or "conferir", b.get("codigo") or "conferir", b.get("codigo_nome") or "", b.get("cnpj") or "",
          b.get("discriminacao") or "", _n(b.get("situacao_anterior")), _n(b.get("situacao_atual"))] for b in bens])

    ri, te = (dec or {}).get("rendimentos_isentos") or {}, (dec or {}).get("tributacao_exclusiva") or {}
    arquivos["2-rendimentos.csv"] = _csv(
        ["Ficha da declaração", "Linha", "Valor"],
        [["Rendimentos Isentos e Não Tributáveis", "Lucros e dividendos recebidos", _n(ri.get("dividendos"))],
         ["Rendimentos Isentos e Não Tributáveis", "Rendimentos de FII e Fiagro", _n(ri.get("rendimentos_fii_fiagro"))],
         ["Rendimentos Isentos e Não Tributáveis", "Ganho com ações em meses com vendas até R$ 20 mil", _n(ri.get("ganho_acoes_ate_20mil"))],
         ["Rendimentos Isentos e Não Tributáveis", "Ganho com FI-Infra", _n(ri.get("ganho_fi_infra"))],
         ["Rendimentos Sujeitos à Tributação Exclusiva", "Juros sobre capital próprio, líquido", _n(te.get("jcp_liquido"))],
         ["Rendimentos Sujeitos à Tributação Exclusiva", "Juros sobre capital próprio, bruto", _n(te.get("jcp_bruto"))],
         ["Rendimentos Sujeitos à Tributação Exclusiva", "IR retido na fonte sobre o JCP", _n(te.get("jcp_irrf"))]]
        + ([["Rendimentos Sujeitos à Tributação Exclusiva", "ETF de renda fixa (" + ", ".join(te.get("etf_renda_fixa_papeis") or []) + "): vendas e distribuições, IR retido pela administradora",
             _n((te.get("etf_renda_fixa_resultado") or 0) + (te.get("etf_renda_fixa_distribuicoes") or 0))]]
           if (te.get("etf_renda_fixa_resultado") or te.get("etf_renda_fixa_distribuicoes")) else [])
        + ([["Rendimentos Tributáveis do Exterior", "Dividendos de BDR (" + ", ".join(ex["papeis"]) + "), confira no informe", _n(ex.get("bdr_dividendos"))]]
           if (ex := (dec or {}).get("tributaveis_exterior") or {}).get("bdr_dividendos") else [])
        + ([["A conferir no informe", "Proventos de ETF e outros (" + ", ".join(ac["papeis"]) + "), o tratamento depende do fundo", _n(ac.get("valor"))]]
           if (ac := (dec or {}).get("a_conferir") or {}).get("valor") else []))

    meses = (ap or {}).get("meses") or []
    linhas_rv, linhas_darf = [], []
    for m in meses:
        c = m.get("categorias") or {}
        com, dt, fii = c.get("comum") or {}, c.get("day_trade") or {}, c.get("fii") or {}
        darf = m.get("darf") or {}
        linhas_rv.append([_mes(m["mes"]), _n(m.get("vendas_acoes_swing")), "sim" if m.get("isento_20k") else "não", _n(m.get("ganho_isento_acoes")),
                          _n(com.get("resultado")), _n(com.get("prejuizo_a_compensar")), _n(com.get("imposto")),
                          _n(dt.get("resultado")), _n(dt.get("prejuizo_a_compensar")), _n(dt.get("imposto")),
                          _n(fii.get("resultado")), _n(fii.get("prejuizo_a_compensar")), _n(fii.get("imposto")),
                          _n((m.get("irrf") or {}).get("abatido")), _n(darf.get("valor") if darf else 0),
                          "faltam compras no livro" if m.get("incompleto") else ""])
        if darf:
            linhas_darf.append([_mes(m["mes"]), darf.get("codigo") or "6015", _n(darf.get("valor")), _data(darf.get("vencimento")),
                                "vencido" if darf.get("vencido") else "em dia"])
    arquivos["3-renda-variavel-mes-a-mes.csv"] = _csv(
        ["Mês", "Vendas de ações (operações comuns)", "Isento pelos R$ 20 mil", "Ganho isento com ações",
         "Comuns: resultado", "Comuns: prejuízo a compensar", "Comuns: imposto",
         "Day trade: resultado", "Day trade: prejuízo a compensar", "Day trade: imposto",
         "FII: resultado", "FII: prejuízo a compensar", "FII: imposto", "IR retido abatido", "DARF do mês", "Observação"], linhas_rv)
    arquivos["4-darfs.csv"] = _csv(["Mês da apuração", "Código", "Valor", "Vencimento", "Situação"], linhas_darf)

    provs = (dec or {}).get("proventos") or []
    arquivos["5-proventos-considerados.csv"] = _csv(
        ["Papel", "Tipo", "Data-com", "Pagamento", "Quantidade", "Valor por papel", "Bruto", "IR retido", "Líquido", "Observação"],
        [[p.get("ticker"), p.get("tipo"), _data(p.get("data_com")), _data(p.get("pagamento")), _n(p.get("quantidade"), 4), _n(p.get("valor_por_papel"), 6),
          _n(p.get("bruto")), _n(p.get("irrf")), _n(p.get("liquido")),
          "; ".join(x for x in ["tipo a conferir" if p.get("tipo_incerto") else "", "data de pagamento estimada" if p.get("estimado_pagamento") else ""] if x)]
         for p in provs])

    # ---- relatório para imprimir (abre no navegador; Imprimir → Salvar como PDF)
    e = html.escape
    r = (ap or {}).get("resumo") or {}
    pz = r.get("prejuizo_a_compensar") or {}

    def tabela(cab: list[str], linhas: list[list], num: set[int] = frozenset()) -> str:
        if not linhas:
            return '<p class="vazio">Nada neste ano.</p>'
        th = "".join(f'<th class="{"n" if i in num else ""}">{e(c)}</th>' for i, c in enumerate(cab))
        tr = "".join("<tr>" + "".join(f'<td class="{"n" if i in num else ""}">{e(str(v if v is not None else ""))}</td>' for i, v in enumerate(l)) + "</tr>" for l in linhas)
        return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"

    ativos = [b for b in bens if (b.get("situacao_atual") or 0) > 0]
    zerados = [b for b in bens if not (b.get("situacao_atual") or 0) > 0 and (b.get("situacao_anterior") or 0) > 0]
    bens_linhas = lambda lista: [[b.get("ticker"), f'{b.get("grupo") or "conferir"} · {b.get("codigo") or "conferir"}', b.get("cnpj") or "—",
                                  b.get("discriminacao") or "", _brl(b.get("situacao_anterior")), _brl(b.get("situacao_atual"))] for b in lista]
    ex, ac = (dec or {}).get("tributaveis_exterior") or {}, (dec or {}).get("a_conferir") or {}
    extras_html = ""
    if ex.get("bdr_dividendos"):
        extras_html += ("<h2>Rendimentos Tributáveis do Exterior</h2>" + tabela(["Linha", "Valor"], [[
            "Dividendos de BDR (" + ", ".join(ex["papeis"]) + "), tributável: confira no informe da corretora", _brl(ex["bdr_dividendos"])]], {1}))
    if ac.get("valor"):
        extras_html += ("<h2>A conferir no informe</h2>" + tabela(["Linha", "Valor"], [[
            "Proventos de ETF e outros (" + ", ".join(ac["papeis"]) + "): o tratamento depende do tipo de fundo", _brl(ac["valor"])]], {1}))
    rel = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Imposto do investidor · {ano}</title>
<style>
  body {{ font: 13px/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: #111; max-width: 960px; margin: 32px auto; padding: 0 24px; }}
  h1 {{ font-size: 26px; margin: 0 0 4px; }} h2 {{ font-size: 18px; margin: 32px 0 8px; }} h3 {{ font-size: 15px; margin: 16px 0 8px; }}
  p {{ margin: 0 0 8px; }} .sub {{ color: #555; }} .vazio {{ color: #777; }}
  .resumo {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin: 16px 0; }}
  .resumo div {{ background: #f3f1ea; border-radius: 12px; padding: 16px; }} .resumo span {{ display: block; font-size: 12px; color: #555; }} .resumo b {{ font-size: 18px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 8px 0 16px; }} th, td {{ text-align: left; padding: 8px; border-bottom: 1px solid #ddd; vertical-align: top; }}
  th {{ font-size: 12px; color: #555; font-weight: 600; }} .n {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
  li {{ margin-bottom: 8px; }} @media print {{ body {{ margin: 0; }} h2 {{ break-after: avoid; }} tr {{ break-inside: avoid; }} }}
</style></head><body>
<h1>Imposto do investidor · {ano}</h1>
<p class="sub">Gerado pelo Carteirada em {datetime.now().strftime("%d/%m/%Y às %H:%M")}, a partir do seu livro de compras e vendas. Confira com as notas de corretagem e o informe de rendimentos antes de declarar.</p>
<div class="resumo">
  <div><span>A pagar em DARF no ano</span><b>{_brl(r.get("darf_total"))}</b></div>
  <div><span>Lucro que ficou isento</span><b>{_brl(r.get("ganho_isento"))}</b></div>
  <div><span>Prejuízo a compensar</span><b>{_brl((pz.get("comum") or 0) + (pz.get("day_trade") or 0) + (pz.get("fii") or 0))}</b></div>
  <div><span>IR retido que sobrou</span><b>{_brl(r.get("irrf_sobra_para_declaracao"))}</b></div>
</div>
<h2>Bens e Direitos</h2>
<h3>Em carteira em 31/12/{ano} (pelo custo de compra)</h3>
{tabela(["Papel", "Grupo · código", "CNPJ", "Discriminação", f"31/12/{ano - 1}", f"31/12/{ano}"], bens_linhas(ativos), {4, 5})}
<h3>Vendidos no ano (declarar com R$ 0,00 em 31/12/{ano})</h3>
{tabela(["Papel", "Grupo · código", "CNPJ", "Discriminação", f"31/12/{ano - 1}", f"31/12/{ano}"], bens_linhas(zerados), {4, 5})}
<h2>Rendimentos Isentos e Não Tributáveis</h2>
{tabela(["Linha", "Valor"], [["Lucros e dividendos recebidos", _brl(ri.get("dividendos"))], ["Rendimentos de FII e Fiagro", _brl(ri.get("rendimentos_fii_fiagro"))],
        ["Ganho com ações em meses com vendas até R$ 20 mil", _brl(ri.get("ganho_acoes_ate_20mil"))], ["Ganho com FI-Infra", _brl(ri.get("ganho_fi_infra"))]], {1})}
<h2>Rendimentos Sujeitos à Tributação Exclusiva</h2>
{tabela(["Linha", "Valor"], [["Juros sobre capital próprio, líquido", _brl(te.get("jcp_liquido"))], ["Bruto", _brl(te.get("jcp_bruto"))], ["IR retido na fonte", _brl(te.get("jcp_irrf"))]], {1})}
{extras_html}
<h2>Renda Variável, mês a mês</h2>
{tabela(["Mês", "Comuns", "Day trade", "FII", "Imposto do mês", "DARF"],
        [[_mes(m["mes"]), _brl(((m.get("categorias") or {}).get("comum") or {}).get("resultado")), _brl(((m.get("categorias") or {}).get("day_trade") or {}).get("resultado")),
          _brl(((m.get("categorias") or {}).get("fii") or {}).get("resultado")), _brl(m.get("ir_bruto")), _brl((m.get("darf") or {}).get("valor")) if m.get("darf") else "—"] for m in meses], {1, 2, 3, 4, 5})}
<h2>DARFs do ano</h2>
{tabela(["Mês da apuração", "Código", "Valor", "Vencimento", "Situação"], [[l[0], l[1], "R$ " + l[2], l[3], l[4]] for l in linhas_darf], {2})}
<h2>Proventos considerados ({len(provs)})</h2>
{tabela(["Papel", "Tipo", "Data-com", "Pagamento", "Quantidade", "Bruto", "Líquido"],
        [[p.get("ticker"), p.get("tipo"), _data(p.get("data_com")), _data(p.get("pagamento")), _n(p.get("quantidade"), 0), _brl(p.get("bruto")), _brl(p.get("liquido"))] for p in provs], {4, 5, 6})}
<h2>Para conferir antes de declarar</h2>
<ul>{"".join(f"<li>{e(a)}</li>" for a in avisos) or "<li>Nenhuma observação.</li>"}</ul>
<h2>Regras que a conta segue</h2>
<p style="white-space:pre-wrap">{e((ap or {}).get("regras") or "")}</p>
</body></html>"""
    arquivos["relatorio-para-imprimir.html"] = rel.encode("utf-8")
    arquivos["LEIA-ME.txt"] = (
        f"Imposto do investidor · {ano}\r\n\r\n"
        "relatorio-para-imprimir.html  abre no navegador; use Imprimir > Salvar como PDF para guardar ou mandar ao contador.\r\n"
        "1-bens-e-direitos.csv         ficha Bens e Direitos, com a discriminação pronta para copiar.\r\n"
        "2-rendimentos.csv             rendimentos isentos e de tributação exclusiva.\r\n"
        "3-renda-variavel-mes-a-mes.csv resultado, prejuízo a compensar e imposto de cada mês.\r\n"
        "4-darfs.csv                   guias do ano, com vencimento.\r\n"
        "5-proventos-considerados.csv  cada dividendo, JCP e rendimento que entrou na conta.\r\n\r\n"
        "Os CSV abrem direto no Excel, Numbers ou Google Planilhas (separador ponto e vírgula, vírgula decimal).\r\n"
        "Este pacote não é importado pelo programa da Receita: os valores são copiados ficha por ficha.\r\n"
        "Confira com as notas de corretagem e o informe de rendimentos da corretora antes de enviar a declaração.\r\n"
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return buf.getvalue(), f"carteirada-imposto-{ano}.zip"
