"""Radar Inteligente de Mercado, Novidades, Concorrentes & Raio-X Completo — Carteirada V3.2.

Investiga automaticamente todo o universo da B3 armazenado em `mercado_ativos` sem depender de filtros manuais:
- 5 categorias independentes: Assimetrias, Dividendos, Lobos (8 metodologias), Movimentações Atípicas e Deterioração.
- Explicação contextual determinística completa em cada descoberta (o quê, quando, quanto, por quê, histórico, setor, riscos, qualidade e fonte).
- "O que mudou desde minha última visita?" com janelas reais disponíveis (última visita, ontem, 7d, 30d, 90d, 6m, 1a).
- Comparação automática de concorrentes operacionalmente compatíveis (medianas, percentis, posição, amostra).
- Raio-X individual completo de qualquer ativo da B3 (mesmo fora da carteira).
"""
import json
import math
import statistics
import time
from datetime import date, datetime, timedelta, timezone

from db import conectar, agora_iso, hoje_iso
from identidade import identificar_ativo
from lobos_v2 import cruzar_lentes_empresa
from dividendos import detectar_dividend_trap

BRT = timezone(timedelta(hours=-3))


def _agora_preciso() -> str:
    """Timestamp ISO-8601 com microssegundos em BRT para controle temporal exato entre visitas e sinais."""
    return datetime.now(BRT).strftime("%Y-%m-%d %H:%M:%S.%f")


def _mediana(vals: list[float]) -> float | None:
    v = [float(x) for x in vals if x is not None and not math.isnan(float(x))]
    return round(statistics.median(v), 2) if v else None


def _percentil(valor: float | None, amostra: list[float], menor_melhor: bool = False) -> float | None:
    if valor is None or not amostra:
        return None
    v = [float(x) for x in amostra if x is not None]
    if not v:
        return None
    if menor_melhor:
        melhores = sum(1 for x in v if x >= valor)
    else:
        melhores = sum(1 for x in v if x <= valor)
    return round((melhores / len(v)) * 100.0, 1)


def _carregar_universo_atual(db_path: str | None = None) -> tuple[list[dict], str]:
    """Carrega o estado mais recente de todos os ativos da memória de mercado."""
    with conectar(db_path) as conn:
        tks_cart = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()}
        tks_fav = {r["ticker"].upper() for r in conn.execute("SELECT ticker FROM mercado_favoritos").fetchall()}
        row_d = conn.execute("SELECT MAX(data_ref) AS md FROM mercado_cotacoes").fetchone()
        data_ref = (row_d["md"] if (row_d and row_d["md"]) else hoje_iso())
        rows = conn.execute(
            """
            SELECT a.ticker, a.nome_comercial, a.classe, a.subtipo, a.setor, a.subsetor,
                   a.status_negociacao, a.liquidez_diaria, a.fonte AS fonte_ativo,
                   c.data_ref AS data_cot, c.preco, c.variacao_pct, c.volume, c.volume_relativo,
                   c.market_cap, c.maxima_52s, c.minima_52s, c.perf_1m, c.perf_1a,
                   c.volatilidade_d, c.rsi14, c.sma50, c.sma200, c.fonte AS fonte_cot,
                   f.pl, f.pvp, f.dy_pct, f.roe, f.roic, f.margem_liquida, f.margem_ebit,
                   f.div_pl, f.liquidez_corrente, f.lpa, f.vpa, f.cresc_lucro_yoy, f.cresc_receita_yoy,
                   f.ebit_ev, f.fcf, f.graham_vi, f.graham_margem_pct, f.preco_teto_bazin, f.margem_bazin_pct,
                   f.piotroski_pontos, f.altman_z
            FROM mercado_ativos a
            LEFT JOIN (
                SELECT c1.* FROM mercado_cotacoes c1
                INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_cotacoes GROUP BY ticker) cm
                ON c1.ticker = cm.ticker AND c1.data_ref = cm.md
            ) c ON a.ticker = c.ticker
            LEFT JOIN (
                SELECT f1.* FROM mercado_fundamentos_historicos f1
                INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_fundamentos_historicos GROUP BY ticker) fm
                ON f1.ticker = fm.ticker AND f1.data_ref = fm.md
            ) f ON a.ticker = f.ticker
            """
        ).fetchall()

    out = []
    for r in rows:
        d = dict(r)
        tk = d["ticker"].upper()
        d["na_carteira"] = tk in tks_cart
        d["favorito"] = tk in tks_fav
        out.append(d)
    return out, data_ref


def _avaliar_selos_lobos_rapido(a: dict) -> dict:
    """Avalia de forma determinística os 8 Lobos (Graham, Buffett, Piotroski, Altman, Greenblatt, Lynch, Bazin, Barsi)."""
    pl, pvp, roic, roe = a.get("pl"), a.get("pvp"), a.get("roic"), a.get("roe")
    dy, ml, div_pl, cresc = a.get("dy_pct"), a.get("margem_liquida"), a.get("div_pl"), a.get("cresc_lucro_yoy")
    gm, bm = a.get("graham_margem_pct"), a.get("margem_bazin_pct")
    setor_norm = (a.get("setor") or "").lower()
    perene = any(w in setor_norm for w in ("financeir", "banco", "utilidade", "energia", "saneamento", "telecom", "segur"))

    # True aprova, False reprova, None = sem o dado necessário ou método que não se aplica à classe (nunca vira reprovação)
    def sel(precisa, regra):
        return None if any(x is None for x in precisa) else bool(regra())

    classe = (a.get("classe") or "").lower()
    fundo = classe in ("fii", "fiagro", "fi_infra", "etf") or "fundo" in setor_norm
    graham = None if fundo else sel((gm, pl, pvp), lambda: gm >= 15.0 and 0 < pl <= 15.0 and 0 < pvp <= 1.8)
    buffett = None if fundo else sel((roic, roe, ml), lambda: roic >= 15.0 and roe >= 15.0 and ml >= 10.0)
    greenblatt = None if fundo else sel((roic, pl), lambda: roic >= 15.0 and 0 < pl <= 12.0)
    lynch = None if fundo else sel((pl, cresc), lambda: pl > 0 and cresc >= 15.0 and (pl / cresc) <= 1.0)
    bazin = None if classe == "etf" else sel((dy, bm), lambda: dy >= 6.0 and bm >= 0.0)
    barsi = None if fundo else sel((dy,), lambda: perene and dy >= 6.0)   # método de ações de setores perenes
    pio = a.get("piotroski_pontos")
    alt = a.get("altman_z")
    piotroski_ok = (pio is not None and pio >= 7)
    altman_ok = (alt is not None and alt >= 2.99)

    aprovados = sum(1 for x in (graham, buffett, greenblatt, lynch, bazin, barsi, piotroski_ok, altman_ok) if x)
    return {
        "graham": graham,
        "buffett": buffett,
        "piotroski": pio,
        "altman": alt,
        "greenblatt": greenblatt,
        "lynch": lynch,
        "bazin": bazin,
        "barsi": barsi,
        "convergencias": aprovados,
    }


def _montar_card_descoberta(
    a: dict,
    categoria: str,
    subtipo: str,
    titulo: str,
    o_que: str,
    quanto: str,
    por_que: str,
    comp_hist: str,
    comp_setor: str,
    riscos: list[str],
    selos: dict,
    severidade: str = "positivo",
) -> dict:
    return {
        "ticker": a["ticker"],
        "nome": a.get("nome_comercial") or a["ticker"],
        "classe": a.get("classe"),
        "setor": a.get("setor"),
        "preco": a.get("preco"),
        "variacao_pct": a.get("variacao_pct"),
        "dy_pct": a.get("dy_pct"),
        "pl": a.get("pl"),
        "pvp": a.get("pvp"),
        "roe": a.get("roe"),
        "roic": a.get("roic"),
        "na_carteira": a.get("na_carteira", False),
        "favorito": a.get("favorito", False),
        "categoria": categoria,
        "subtipo": subtipo,
        "titulo": titulo,
        "severidade": severidade,
        "contexto": {
            "o_que_aconteceu": o_que,
            "quando": a.get("data_cot") or hoje_iso(),
            "quanto_mudou": quanto,
            "por_que_identificado": por_que,
            "comparacao_historico": comp_hist,
            "comparacao_setor": comp_setor,
            "riscos_contraditorios": riscos or ["Sem risco contraditório crítico detectado nos indicadores atuais."],
            "qualidade_dados": "OBSERVADO_B3" if a.get("preco") else "PARCIAL",
            "fonte": a.get("fonte_cot") or a.get("fonte_ativo") or "Memória de Mercado B3",
        },
        "selos_lobos": selos,
    }


def processar_descobertas_radar(db_path: str | None = None) -> dict:
    """Executa automaticamente as 5 categorias do Radar Inteligente sobre TODO o universo da B3 e salva em `mercado_sinais`."""
    t0 = time.perf_counter()
    universo, data_ref = _carregar_universo_atual(db_path=db_path)
    if not universo:
        return {"ok": False, "status": "SEM_DADOS", "motivo": "Memória de mercado vazia — sincronize a B3 primeiro."}

    # Medianas setoriais (por classe + setor) para comparação justa
    setor_pl: dict[tuple[str, str], list[float]] = {}
    setor_pvp: dict[tuple[str, str], list[float]] = {}
    setor_dy: dict[tuple[str, str], list[float]] = {}
    setor_perf1a: dict[tuple[str, str], list[float]] = {}
    for a in universo:
        k = (a.get("classe") or "", a.get("setor") or "Geral")
        if a.get("pl") and 0 < a["pl"] < 150:
            setor_pl.setdefault(k, []).append(float(a["pl"]))
        if a.get("pvp") and 0 < a["pvp"] < 30:
            setor_pvp.setdefault(k, []).append(float(a["pvp"]))
        if a.get("dy_pct") is not None and 0 <= a["dy_pct"] <= 40:
            setor_dy.setdefault(k, []).append(float(a["dy_pct"]))
        if a.get("perf_1a") is not None:
            setor_perf1a.setdefault(k, []).append(float(a["perf_1a"]))

    med_pl = {k: _mediana(v) for k, v in setor_pl.items()}
    med_pvp = {k: _mediana(v) for k, v in setor_pvp.items()}
    med_dy = {k: _mediana(v) for k, v in setor_dy.items()}
    med_p1a = {k: _mediana(v) for k, v in setor_perf1a.items()}

    # Histórico de proventos recentes e demonstrações disponíveis (para motores completos dos Lobos)
    hoje_s = hoje_iso()
    d7 = (date.today() + timedelta(days=7)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        prov_rows = [
            dict(r) for r in conn.execute(
                "SELECT ticker, tipo_evento, valor_por_ativo, data_com, data_pagamento, status_pagamento, recorrencia FROM proventos WHERE status != 'CANCELADO'"
            ).fetchall()
        ]
        tks_com_demo = {
            r["ticker"].upper()
            for r in conn.execute("SELECT DISTINCT UPPER(ticker) AS ticker FROM demonstracoes").fetchall()
        }
    prov_por_tk: dict[str, list[dict]] = {}
    for pr in prov_rows:
        prov_por_tk.setdefault(pr["ticker"].upper(), []).append(pr)

    descobertas: dict[str, list[dict]] = {
        "assimetrias": [],
        "dividendos": [],
        "lobos": [],
        "atipicos": [],
        "deterioracao": [],
    }

    for a in universo:
        if not a.get("preco") or float(a.get("liquidez_diaria") or 0) < 50000:
            continue
        tk = a["ticker"]
        k_set = (a.get("classe") or "", a.get("setor") or "Geral")
        pl, pvp, dy = a.get("pl"), a.get("pvp"), a.get("dy_pct")
        roe, roic, ml = a.get("roe"), a.get("roic"), a.get("margem_liquida")
        div_pl, cresc_l, fcf = a.get("div_pl"), a.get("cresc_lucro_yoy"), a.get("fcf")
        p1a, p1m, var_d = a.get("perf_1a"), a.get("perf_1m"), a.get("variacao_pct")
        vol_rel, vold, rsi14 = a.get("volume_relativo"), a.get("volatilidade_d"), a.get("rsi14")
        max52, min52, sma50, sma200 = a.get("maxima_52s"), a.get("minima_52s"), a.get("sma50"), a.get("sma200")
        px = float(a["preco"])
        selos = _avaliar_selos_lobos_rapido(a)
        # Integra motores completos dos Lobos (Graham, Buffett, Piotroski, Altman, Greenblatt, Lynch, Bazin) quando há demonstrações
        if tk in tks_com_demo:
            try:
                ln = cruzar_lentes_empresa(tk, db_path=db_path)
                met = ln.get("metodologias") or {}
                pio_m = met.get("piotroski") or {}
                alt_m = met.get("altman") or {}
                gra_m = met.get("graham") or {}
                buf_m = met.get("buffett") or {}
                grb_m = met.get("greenblatt") or {}
                lyn_m = met.get("lynch") or {}
                baz_m = met.get("bazin") or {}
                if pio_m.get("pontos") is not None:
                    selos["piotroski"] = pio_m["pontos"]
                if alt_m.get("z_score") is not None:
                    selos["altman"] = alt_m["z_score"]
                if gra_m.get("status") == "CALCULADO" and gra_m.get("margem_seguranca_pct") is not None:
                    selos["graham"] = bool(gra_m["margem_seguranca_pct"] >= 15.0)
                if buf_m.get("status") == "CALCULADO" and buf_m.get("roic_pct") is not None:
                    selos["buffett"] = bool(buf_m["roic_pct"] >= 15.0)
                if grb_m.get("status") == "CALCULADO" and grb_m.get("earnings_yield_pct") is not None and grb_m.get("roic_pct") is not None:
                    selos["greenblatt"] = bool(grb_m["earnings_yield_pct"] >= 8.0 and grb_m["roic_pct"] >= 15.0)
                if lyn_m.get("status") == "CALCULADO" and lyn_m.get("peg") is not None:
                    selos["lynch"] = bool(0 < lyn_m["peg"] <= 1.0)
                if baz_m.get("status") == "CALCULADO" and baz_m.get("margem_teto_pct") is not None:
                    selos["bazin"] = bool(baz_m["margem_teto_pct"] >= 0.0)
                selos["convergencias"] = sum(
                    1 for x in (
                        selos["graham"], selos["buffett"], selos["greenblatt"],
                        selos["lynch"], selos["bazin"], selos["barsi"],
                        (selos["piotroski"] is not None and selos["piotroski"] >= 7),
                        (selos["altman"] is not None and selos["altman"] >= 2.99),
                    ) if x
                )
            except Exception:
                pass

        m_pl = med_pl.get(k_set)
        m_dy = med_dy.get(k_set)
        m_p1a = med_p1a.get(k_set)
        comp_setor_pl = f"P/L {pl:.1f} vs mediana setorial {m_pl:.1f}" if (pl and m_pl) else f"Setor {a.get('setor')}"
        comp_setor_dy = f"DY {dy:.1f}% vs mediana setorial {m_dy:.1f}%" if (dy is not None and m_dy is not None) else f"Setor {a.get('setor')}"

        riscos_comuns = []
        if div_pl is not None and div_pl > 2.0:
            riscos_comuns.append(f"Endividamento elevado (Dív/PL {div_pl:.2f}x).")
        if ml is not None and ml < 5.0:
            riscos_comuns.append(f"Margem líquida apertada ({ml:.1f}%).")
        if fcf is not None and fcf < 0:
            riscos_comuns.append("Fluxo de caixa livre negativo no TTM.")

        # 1) RADAR DE ASSIMETRIAS
        if p1a is not None and p1a <= -10.0 and cresc_l is not None and cresc_l >= 10.0:
            descobertas["assimetrias"].append(_montar_card_descoberta(
                a, "assimetrias", "preco_cai_lucro_cresce",
                f"{tk} — Divergência entre preço e lucro",
                f"Cotação caiu {abs(p1a):.1f}% em 12 meses enquanto o LPA cresceu {cresc_l:.1f}%.",
                f"Preço {p1a:+.1f}% | Lucro +{cresc_l:.1f}%",
                "Queda de preço combinada com expansão de lucro amplia a margem de segurança implícita.",
                f"Desempenho 12m: {p1a:+.1f}% (máxima 52s: R$ {max52:.2f})." if max52 else f"Desempenho 12m: {p1a:+.1f}%.",
                comp_setor_pl, riscos_comuns, selos, "positivo",
            ))
        elif pl and m_pl and 0 < pl <= m_pl * 0.70 and roic is not None and roic >= 12.0:
            desc_pct = round((1.0 - pl / m_pl) * 100.0, 1)
            descobertas["assimetrias"].append(_montar_card_descoberta(
                a, "assimetrias", "desconto_setorial_qualidade",
                f"{tk} — Desconto relevante frente ao setor",
                f"Negocia a P/L {pl:.1f} ({desc_pct:.1f}% abaixo da mediana do setor) mantendo ROIC de {roic:.1f}%.",
                f"Desconto -{desc_pct:.1f}% vs setor | ROIC {roic:.1f}%",
                "Múltiplo comprimido em empresa com retorno sobre capital acima de 12%.",
                f"Margem Graham: {a.get('graham_margem_pct'):+.1f}%." if a.get("graham_margem_pct") is not None else "Valuation abaixo dos pares.",
                comp_setor_pl, riscos_comuns, selos, "positivo",
            ))

        # 2) RADAR DE DIVIDENDOS
        if dy is not None and dy >= 6.0 and a.get("margem_bazin_pct") is not None and a["margem_bazin_pct"] > 0:
            if (fcf is not None and fcf < 0) or (p1a is not None and p1a <= -25.0 and dy >= 12.0):
                descobertas["dividendos"].append(_montar_card_descoberta(
                    a, "dividendos", "possivel_dividend_trap",
                    f"{tk} — Alerta de possível Dividend Trap",
                    f"DY aparente de {dy:.1f}% acompanhado de queda de cotação ({p1a or 0:.1f}%) ou FCF negativo.",
                    f"DY {dy:.1f}% | 12m {p1a or 0:+.1f}%",
                    "Yield elevado pode refletir queda de preço ou distribuição acima da geração de caixa.",
                    f"Preço-teto Bazin R$ {a.get('preco_teto_bazin')}.",
                    comp_setor_dy, riscos_comuns + ["DY pode estar distorcido por queda recente ou lucro não recorrente."],
                    selos, "alerta",
                ))
            else:
                descobertas["dividendos"].append(_montar_card_descoberta(
                    a, "dividendos", "abaixo_teto_bazin",
                    f"{tk} — Abaixo do Preço-Teto de Bazin",
                    f"DY de {dy:.1f}% com margem de +{a['margem_bazin_pct']:.1f}% abaixo do teto de R$ {a['preco_teto_bazin']:.2f}.",
                    f"DY {dy:.1f}% | Margem +{a['margem_bazin_pct']:.1f}%",
                    "Atende critério de renda mínima (>= 6% a.a.) com desconto frente ao preço-teto.",
                    f"Teto Bazin (6%): R$ {a['preco_teto_bazin']:.2f} vs cotação R$ {px:.2f}.",
                    comp_setor_dy, riscos_comuns, selos, "positivo",
                ))
        for pr in prov_por_tk.get(tk, []):
            if pr.get("data_com") and hoje_s <= pr["data_com"] <= d7:
                descobertas["dividendos"].append(_montar_card_descoberta(
                    a, "dividendos", "data_com_proxima",
                    f"{tk} — Data-Com confirmada nos próximos 7 dias",
                    f"Provento ({pr['tipo_evento']}) de R$ {pr['valor_por_ativo']:.4f} com Data-Com em {pr['data_com']}.",
                    f"R$ {pr['valor_por_ativo']:.4f}/ativo",
                    "Evento corporativo próximo registrado na agenda de dividendos.",
                    f"Pagamento previsto: {pr.get('data_pagamento') or 'ausente'}.",
                    comp_setor_dy, [], selos, "info",
                ))
                break

        # 3) RADAR DOS LOBOS (convergência >= 3 metodologias)
        if selos["convergencias"] >= 3:
            nomes_ok = [k.capitalize() for k in ("graham", "buffett", "greenblatt", "lynch", "bazin", "barsi") if selos.get(k)]
            descobertas["lobos"].append(_montar_card_descoberta(
                a, "lobos", "convergencia_lobos",
                f"{tk} — Convergência de {selos['convergencias']} metodologias dos Lobos",
                f"Aprovado simultaneamente em: {', '.join(nomes_ok)}.",
                f"{selos['convergencias']} lentes convergentes",
                "Múltiplas filosofias independentes (valor, qualidade, renda) apontam na mesma direção.",
                f"Graham VI R$ {a.get('graham_vi')} | Bazin R$ {a.get('preco_teto_bazin')}.",
                comp_setor_pl, riscos_comuns, selos, "positivo",
            ))

        # 4) RADAR DE MOVIMENTAÇÕES ATÍPICAS
        if vol_rel is not None and vol_rel >= 2.2:
            descobertas["atipicos"].append(_montar_card_descoberta(
                a, "atipicos", "volume_anormal",
                f"{tk} — Volume {vol_rel:.1f}x acima do habitual",
                f"Volume financeiro negociado atingiu {vol_rel:.2f}x a média de 10 pregões com variação de {var_d:+.2f}%.",
                f"Volume {vol_rel:.2f}x | Dia {var_d:+.2f}%",
                "Fluxo atípico sinaliza entrada ou saída institucional relevante.",
                f"RSI(14): {rsi14:.1f}." if rsi14 else "Monitorar confirmação no fechamento.",
                f"Variação 12m {p1a or 0:+.1f}% vs setor {m_p1a or 0:+.1f}%.", riscos_comuns, selos, "info",
            ))
        elif max52 and px >= max52 * 0.985 and p1m is not None and p1m > 5.0:
            descobertas["atipicos"].append(_montar_card_descoberta(
                a, "atipicos", "rompimento_maxima_52s",
                f"{tk} — Próximo/rompendo máxima de 52 semanas",
                f"Cotação R$ {px:.2f} está junto da máxima de 52s (R$ {max52:.2f}), com alta de {p1m:+.1f}% no mês.",
                f"1m {p1m:+.1f}% | Máx 52s R$ {max52:.2f}",
                "Liderança técnica em tendência de alta confirmada.",
                f"SMA50: R$ {sma50:.2f} | SMA200: R$ {sma200:.2f}." if (sma50 and sma200) else "Tendência ascendente.",
                f"Setor {a.get('setor')}.", riscos_comuns, selos, "positivo",
            ))
        elif m_p1a is not None and p1a is not None and (p1a - m_p1a) <= -20.0:
            if p1a < 0:
                tit_desv = f"{tk} — Queda desproporcional frente ao setor"
                txt_desv = f"Caiu {abs(p1a):.1f}% em 12m frente à mediana setorial de {m_p1a:+.1f}% (desvio de {p1a - m_p1a:.1f} p.p.)."
            else:
                tit_desv = f"{tk} — Desempenho abaixo da mediana do setor"
                txt_desv = f"Subiu {p1a:.1f}% em 12m, ficando {abs(p1a - m_p1a):.1f} p.p. abaixo da mediana setorial ({m_p1a:+.1f}%)."
            descobertas["atipicos"].append(_montar_card_descoberta(
                a, "atipicos", "queda_desproporcional_setor",
                tit_desv,
                txt_desv,
                f"Desvio {p1a - m_p1a:+.1f} p.p. vs setor",
                "Divergência forte em relação aos concorrentes exige investigar se é oportunidade ou deterioração.",
                f"Mínima 52s: R$ {min52:.2f}." if min52 else "Desempenho atrasado.",
                comp_setor_pl, riscos_comuns, selos, "alerta",
            ))

        # 5) RADAR DE DETERIORAÇÃO
        sinais_det = []
        if cresc_l is not None and cresc_l <= -25.0:
            sinais_det.append(f"queda de lucro ({cresc_l:.1f}% YoY)")
        if div_pl is not None and div_pl >= 2.5:
            sinais_det.append(f"alavancagem elevada (Dív/PL {div_pl:.2f}x)")
        if ml is not None and ml < 0:
            sinais_det.append(f"margem líquida negativa ({ml:.1f}%)")
        if fcf is not None and fcf < 0:
            sinais_det.append("fluxo de caixa livre negativo")
        if len(sinais_det) >= 2:
            descobertas["deterioracao"].append(_montar_card_descoberta(
                a, "deterioracao", "deterioracao_multipla",
                f"{tk} — Sinais de deterioração fundamentalista",
                f"Combinação de {', '.join(sinais_det)}.",
                f"{len(sinais_det)} alertas simultâneos",
                "Deterioração operacional e financeira eleva o risco de perda permanente de capital.",
                f"Desempenho 12m: {p1a or 0:+.1f}%.",
                comp_setor_pl, sinais_det, selos, "negativo",
            ))

    # Ordena cada categoria por relevância e salva sinais em `mercado_sinais`
    descobertas["assimetrias"].sort(key=lambda x: abs(x.get("pl") or 99))
    descobertas["dividendos"].sort(key=lambda x: (x.get("dy_pct") or 0), reverse=True)
    descobertas["lobos"].sort(key=lambda x: x["selos_lobos"]["convergencias"], reverse=True)
    descobertas["atipicos"].sort(key=lambda x: abs(x.get("variacao_pct") or 0), reverse=True)
    descobertas["deterioracao"].sort(key=lambda x: len(x["contexto"]["riscos_contraditorios"]), reverse=True)

    # Persiste TODOS os sinais gerados (SEM limite artificial antes dos filtros!) e encerra sinais expirados
    now = _agora_preciso()
    rows_sinais = []
    chaves_ativas: set[tuple[str, str, str]] = set()
    for cat, lst in descobertas.items():
        for item in lst:
            chave = (cat, item["subtipo"], item["ticker"])
            chaves_ativas.add(chave)
            rows_sinais.append((
                data_ref, cat, item["subtipo"], item["ticker"], item["titulo"],
                json.dumps(item, ensure_ascii=False), item["severidade"],
                item["contexto"]["qualidade_dados"], item["contexto"]["fonte"], now,
            ))

    sinais_encerrados = 0
    with conectar(db_path) as conn:
        # Encerra sinais anteriormente ativos em data_ref que deixaram de atender aos critérios
        existentes = conn.execute(
            "SELECT id, categoria, subtipo, ticker FROM mercado_sinais WHERE data_ref = ? AND ativo = 1",
            (data_ref,),
        ).fetchall()
        ids_expirar = [
            r["id"] for r in existentes
            if (r["categoria"], r["subtipo"], r["ticker"]) not in chaves_ativas
        ]
        if ids_expirar:
            sinais_encerrados = len(ids_expirar)
            conn.executemany(
                "UPDATE mercado_sinais SET ativo = 0, encerrado_em = ? WHERE id = ?",
                [(now, eid) for eid in ids_expirar],
            )
        if rows_sinais:
            conn.executemany(
                """
                INSERT INTO mercado_sinais (
                    data_ref, categoria, subtipo, ticker, titulo, contexto_json,
                    severidade, qualidade_dados, fonte, criado_em, ativo, encerrado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '')
                ON CONFLICT(data_ref, categoria, subtipo, ticker) DO UPDATE SET
                    titulo = excluded.titulo,
                    contexto_json = excluded.contexto_json,
                    severidade = excluded.severidade,
                    qualidade_dados = excluded.qualidade_dados,
                    fonte = excluded.fonte,
                    criado_em = CASE WHEN mercado_sinais.ativo = 1 THEN mercado_sinais.criado_em ELSE excluded.criado_em END,
                    ativo = 1,
                    encerrado_em = ''
                """,
                rows_sinais,
            )

    dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "data_ref": data_ref,
        "tempo_ms": dur_ms,
        "contagens": {k: len(v) for k, v in descobertas.items()},
        "total_descobertas": sum(len(v) for v in descobertas.values()),
        "sinais_encerrados": sinais_encerrados,
        "descobertas": descobertas,
    }


def consultar_radar_inteligente(
    categoria: str = "descobertas",
    escopo: str = "mercado",
    classe: str = "",
    setor: str = "",
    pagina: int = 1,
    por_pagina: int = 80,
    registrar_visita: bool = False,
    status_sinal: str = "ativos",
    agrupar_emissor: bool = False,
    db_path: str | None = None,
) -> dict:
    """Retorna a visão do Radar Inteligente filtrada por categoria/escopo com paginação real sobre sinais."""
    t0 = time.perf_counter()
    with conectar(db_path) as conn:
        tks_cart = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()}
        tks_fav = {r["ticker"].upper() for r in conn.execute("SELECT ticker FROM mercado_favoritos").fetchall()}
        if registrar_visita:
            conn.execute("INSERT INTO mercado_visitas (visitado_em) VALUES (?)", (_agora_preciso(),))
        cnt_sig = conn.execute("SELECT COUNT(*) FROM mercado_sinais").fetchone()[0]

    if cnt_sig == 0:
        processar_descobertas_radar(db_path=db_path)

    st_f = (status_sinal or "ativos").strip().lower()
    with conectar(db_path) as conn:
        row_d = conn.execute("SELECT MAX(data_ref) AS md FROM mercado_sinais").fetchone()
        data_ref = row_d["md"] if (row_d and row_d["md"]) else hoje_iso()
        if st_f == "encerrados":
            rows = conn.execute(
                "SELECT categoria, contexto_json, ativo, encerrado_em FROM mercado_sinais WHERE data_ref = ? AND ativo = 0 ORDER BY id ASC",
                (data_ref,),
            ).fetchall()
        elif st_f == "todos":
            rows = conn.execute(
                "SELECT categoria, contexto_json, ativo, encerrado_em FROM mercado_sinais WHERE data_ref = ? ORDER BY ativo DESC, id ASC",
                (data_ref,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT categoria, contexto_json, ativo, encerrado_em FROM mercado_sinais WHERE data_ref = ? AND ativo = 1 ORDER BY id ASC",
                (data_ref,),
            ).fetchall()

    cls_f = (classe or "").strip().lower()
    set_f = (setor or "").strip().lower()
    itens = []
    por_cat: dict[str, int] = {"assimetrias": 0, "dividendos": 0, "lobos": 0, "atipicos": 0, "deterioracao": 0}
    emissores_vistos: set[tuple[str, str]] = set()
    for r in rows:
        item = json.loads(r["contexto_json"] or "{}")
        tk = (item.get("ticker") or "").upper()
        item["na_carteira"] = tk in tks_cart
        item["favorito"] = tk in tks_fav
        item["status_sinal"] = "ativo" if int(r["ativo"] or 0) == 1 else "encerrado"
        item["encerrado_em"] = r["encerrado_em"] or ""
        emissor_raiz = tk[:4] if len(tk) >= 4 else tk
        item["emissor_raiz"] = emissor_raiz
        if escopo == "carteira" and not item["na_carteira"]:
            continue
        if escopo == "fora_carteira" and item["na_carteira"]:
            continue
        if escopo == "favoritos" and not item["favorito"]:
            continue
        if cls_f and (item.get("classe") or "").lower() != cls_f:
            continue
        if set_f and set_f not in (item.get("setor") or "").lower():
            continue
        cat_r = r["categoria"]
        if agrupar_emissor:
            chave_em = (cat_r, emissor_raiz)
            if chave_em in emissores_vistos:
                continue
            emissores_vistos.add(chave_em)
        por_cat[cat_r] = por_cat.get(cat_r, 0) + 1
        if categoria in ("descobertas", "todas", "") or cat_r == categoria:
            itens.append(item)

    pag = max(1, int(pagina or 1))
    pp = max(1, min(500, int(por_pagina or 80)))
    total_filtrado = len(itens)
    total_paginas = max(1, math.ceil(total_filtrado / pp))
    if pag > total_paginas:
        pag = total_paginas
    ini = (pag - 1) * pp
    fim = ini + pp

    return {
        "ok": True,
        "data_ref": data_ref,
        "categoria": categoria,
        "escopo": escopo,
        "status_sinal": st_f,
        "agrupar_emissor": bool(agrupar_emissor),
        "tempo_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "contagens": por_cat,
        "total": total_filtrado,
        "pagina": pag,
        "por_pagina": pp,
        "total_paginas": total_paginas,
        "itens": itens[ini:fim],
    }


def novidades_desde(janela: str = "ultima_visita", db_path: str | None = None) -> dict:
    """Seção automática 'O que mudou desde minha última visita?' com controle temporal preciso."""
    hoje = date.today()
    with conectar(db_path) as conn:
        datas_snap = [
            r["data_ref"]
            for r in conn.execute("SELECT DISTINCT data_ref FROM mercado_snapshots ORDER BY data_ref DESC").fetchall()
        ]
        visitas = [r["visitado_em"] for r in conn.execute("SELECT visitado_em FROM mercado_visitas ORDER BY id DESC LIMIT 2").fetchall()]
        tks_fav = {r["ticker"].upper() for r in conn.execute("SELECT ticker FROM mercado_favoritos").fetchall()}

    if not datas_snap:
        return {"ok": True, "status": "SEM_HISTORICO", "periodos_disponiveis": [], "novidades": {}}

    d_mais_antiga = datetime.strptime(datas_snap[-1], "%Y-%m-%d").date()
    span_dias = (hoje - d_mais_antiga).days

    periodos_disponiveis = []
    if len(visitas) >= 2:
        periodos_disponiveis.append("ultima_visita")
    for nome_p, d_req in (("ontem", 1), ("7d", 7), ("30d", 30), ("90d", 90), ("6m", 180), ("1a", 365)):
        if span_dias >= d_req or (len(datas_snap) >= 2 and nome_p == "ontem"):
            periodos_disponiveis.append(nome_p)

    dias_map = {"ontem": 1, "7d": 7, "30d": 30, "90d": 90, "6m": 180, "1a": 365}
    usar_ts_preciso = (janela == "ultima_visita" and len(visitas) >= 2)
    if usar_ts_preciso:
        ts_corte = visitas[1]
        data_corte = ts_corte[:10]
    else:
        data_corte = (hoje - timedelta(days=dias_map.get(janela, 7))).strftime("%Y-%m-%d")
        ts_corte = data_corte + " 00:00:00"

    with conectar(db_path) as conn:
        if usar_ts_preciso:
            alteracoes = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM mercado_alteracoes WHERE criado_em > ? ORDER BY ABS(COALESCE(variacao_pct, 0)) DESC LIMIT 60",
                    (ts_corte,),
                ).fetchall()
            ]
            eventos = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM mercado_eventos WHERE criado_em > ? ORDER BY id DESC LIMIT 30",
                    (ts_corte,),
                ).fetchall()
            ]
            novos_prov = [
                dict(r) for r in conn.execute(
                    "SELECT ticker, tipo_evento, valor_por_ativo, data_com, data_pagamento, status_pagamento FROM proventos WHERE status != 'CANCELADO' AND data_coleta > ? ORDER BY id DESC LIMIT 20",
                    (ts_corte,),
                ).fetchall()
            ]
            novos_sinais = [
                json.loads(r["contexto_json"] or "{}")
                for r in conn.execute(
                    "SELECT contexto_json FROM mercado_sinais WHERE ativo = 1 AND criado_em > ? ORDER BY id DESC LIMIT 30",
                    (ts_corte,),
                ).fetchall()
            ]
        else:
            alteracoes = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM mercado_alteracoes WHERE data_ref >= ? ORDER BY ABS(COALESCE(variacao_pct, 0)) DESC LIMIT 60",
                    (data_corte,),
                ).fetchall()
            ]
            eventos = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM mercado_eventos WHERE data_ref >= ? ORDER BY id DESC LIMIT 30",
                    (data_corte,),
                ).fetchall()
            ]
            novos_prov = [
                dict(r) for r in conn.execute(
                    "SELECT ticker, tipo_evento, valor_por_ativo, data_com, data_pagamento, status_pagamento FROM proventos WHERE status != 'CANCELADO' AND substr(data_coleta, 1, 10) >= ? ORDER BY id DESC LIMIT 20",
                    (data_corte,),
                ).fetchall()
            ]
            novos_sinais = [
                json.loads(r["contexto_json"] or "{}")
                for r in conn.execute(
                    "SELECT contexto_json FROM mercado_sinais WHERE ativo = 1 AND data_ref >= ? ORDER BY id DESC LIMIT 30",
                    (data_corte,),
                ).fetchall()
            ]

    valuation_alt = [a for a in alteracoes if a["campo"] in ("pl", "pvp", "graham_margem_pct", "dy_pct")]
    melhoras = [a for a in alteracoes if a["campo"] in ("roe", "roic", "margem_liquida") and (a.get("variacao_pct") or 0) > 0]
    pioras = [a for a in alteracoes if a["campo"] in ("roe", "roic", "margem_liquida") and (a.get("variacao_pct") or 0) < 0]
    fav_alt = [a for a in alteracoes if a["ticker"].upper() in tks_fav]

    return {
        "ok": True,
        "status": "DISPONIVEL",
        "janela": janela,
        "data_corte": data_corte,
        "periodos_disponiveis": periodos_disponiveis,
        "resumo": {
            "novos_ativos": len([e for e in eventos if e["tipo"] == "NOVO_ATIVO_B3"]),
            "novos_proventos": len(novos_prov),
            "alteracoes_valuation": len(valuation_alt),
            "melhoras_fundamentos": len(melhoras),
            "pioras_fundamentos": len(pioras),
            "alteracoes_favoritos": len(fav_alt),
            "novos_sinais": len(novos_sinais),
        },
        "novos_ativos": [e for e in eventos if e["tipo"] == "NOVO_ATIVO_B3"][:10],
        "novos_proventos": novos_prov[:10],
        "alteracoes_valuation": valuation_alt[:10],
        "melhoras_fundamentos": melhoras[:10],
        "pioras_fundamentos": pioras[:10],
        "alteracoes_favoritos": fav_alt[:10],
        "novos_sinais": novos_sinais[:10],
    }


def comparar_concorrentes(ticker: str, limite: int = 8, db_path: str | None = None) -> dict:
    """Identifica automaticamente concorrentes operacionalmente compatíveis e calcula medianas, percentis e ranking."""
    tk = ticker.strip().upper()
    universo, data_ref = _carregar_universo_atual(db_path=db_path)
    alvo = next((x for x in universo if x["ticker"].upper() == tk), None)
    if not alvo:
        return {"ok": False, "erro": f"Ativo {tk} não encontrado na memória de mercado."}

    ident_alvo = identificar_ativo(tk, nome=alvo.get("nome_comercial") or tk, classe=alvo.get("classe") or "acao_br", setor_informado=alvo.get("setor") or "")
    cls_alvo = (alvo.get("classe") or "").lower()
    sub_alvo = (alvo.get("subsetor") or "").lower()
    set_alvo = (alvo.get("setor") or "").lower()

    # Filtra estritamente mesma classe, modelo operacional compatível e EMISSOR ÚNICO (nunca PETR3 como concorrente de PETR4!)
    emissor_alvo = ident_alvo["emissor_id"]
    pares_por_emissor: dict[str, dict] = {emissor_alvo: alvo}
    outras_classes_emissor: list[str] = []
    for a in universo:
        if (a.get("classe") or "").lower() != cls_alvo:
            continue
        if not a.get("preco"):
            continue
        ident_a = identificar_ativo(a["ticker"], nome=a.get("nome_comercial") or a["ticker"], classe=cls_alvo, setor_informado=a.get("setor") or "")
        emissor_a = ident_a["emissor_id"]
        if emissor_a == emissor_alvo:
            if a["ticker"] != tk:
                outras_classes_emissor.append(a["ticker"])
            continue
        mesmo_sub = bool(sub_alvo and (a.get("subsetor") or "").lower() == sub_alvo)
        mesmo_set = bool(set_alvo and (a.get("setor") or "").lower() == set_alvo)
        mesmo_canon = (ident_a["setor_id"] != "geral" and ident_a["setor_id"] == ident_alvo["setor_id"])
        if mesmo_canon or mesmo_sub or mesmo_set:
            prev = pares_por_emissor.get(emissor_a)
            if prev is None or float(a.get("liquidez_diaria") or 0) > float(prev.get("liquidez_diaria") or 0):
                pares_por_emissor[emissor_a] = a

    pares = list(pares_por_emissor.values())
    pares.sort(key=lambda x: (x["ticker"] == tk, float(x.get("liquidez_diaria") or 0)), reverse=True)
    amostra_n = len(pares)

    metricas_comp = {}
    for campo, menor_melhor in (("pl", True), ("pvp", True), ("dy_pct", False), ("roe", False), ("roic", False), ("margem_liquida", False), ("volatilidade_d", True)):
        vals = [float(p[campo]) for p in pares if p.get(campo) is not None and (campo not in ("pl", "pvp") or float(p[campo]) > 0)]
        val_alvo = alvo.get(campo)
        ordenados = sorted([p for p in pares if p.get(campo) is not None and (campo not in ("pl", "pvp") or float(p[campo]) > 0)], key=lambda x: float(x[campo]), reverse=not menor_melhor)
        pos = next((i + 1 for i, p in enumerate(ordenados) if p["ticker"] == tk), None)
        metricas_comp[campo] = {
            "ativo": val_alvo,
            "mediana_setor": _mediana(vals),
            "percentil": _percentil(val_alvo, vals, menor_melhor=menor_melhor),
            "posicao_ranking": pos,
            "tamanho_amostra": len(vals),
        }

    concorrentes = [
        {
            "ticker": p["ticker"],
            "nome": p.get("nome_comercial") or p["ticker"],
            "preco": p.get("preco"),
            "variacao_pct": p.get("variacao_pct"),
            "market_cap": p.get("market_cap"),
            "pl": p.get("pl"),
            "pvp": p.get("pvp"),
            "dy_pct": p.get("dy_pct"),
            "roe": p.get("roe"),
            "roic": p.get("roic"),
            "margem_liquida": p.get("margem_liquida"),
            "volatilidade_d": p.get("volatilidade_d"),
        }
        for p in pares if p["ticker"] != tk
    ][:limite]

    return {
        "ok": True,
        "ticker": tk,
        "classe": cls_alvo,
        "setor": alvo.get("setor"),
        "subsetor": alvo.get("subsetor"),
        "setor_canonico": ident_alvo["setor_nome"],
        "tamanho_amostra": amostra_n,
        "comparativo_setorial": metricas_comp,
        "concorrentes": concorrentes,
    }


def indicadores_no_preco(f: dict, preco: float, p_ref: float | None) -> dict:
    """Refaz os índices que dependem da cotação com o preço de agora. LPA, VPA, valor de Graham e provento por ação
    não dependem do preço; P/L, P/VP, DY e as margens de segurança sim. Sem a base, o índice fica como veio (anotado)."""
    f = dict(f)
    refeitos = []
    if f.get("lpa"):
        f["pl"] = round(preco / f["lpa"], 2) if f["lpa"] > 0 else None
        refeitos.append("P/L")
    if f.get("vpa"):
        f["pvp"] = round(preco / f["vpa"], 2) if f["vpa"] > 0 else None
        refeitos.append("P/VP")
    dpa = (f["preco_teto_bazin"] * 0.06) if f.get("preco_teto_bazin") else (
        f["dy_pct"] / 100 * p_ref if f.get("dy_pct") is not None and p_ref else None)
    if dpa is not None:
        f["dy_pct"] = round(dpa / preco * 100, 2)
        refeitos.append("DY")
    if f.get("graham_vi"):
        f["graham_margem_pct"] = round((f["graham_vi"] / preco - 1) * 100, 1)
    if f.get("preco_teto_bazin"):
        f["margem_bazin_pct"] = round((f["preco_teto_bazin"] / preco - 1) * 100, 1)
    f["preco_base_indices"] = preco
    f["indices_refeitos_no_preco"] = refeitos
    return f


def _indicadores_exterior(tk: str, db_path: str | None = None) -> dict:
    """Ações dos EUA: os números da SEC (via TradingView) que os Lobos já usam, no formato do Resumo."""
    try:
        from demonstracoes import carregar_demonstracao, atualizar_demonstracoes
        d = carregar_demonstracao(tk, db_path=db_path)
        if not d.get("ttm") and not d.get("extras"):
            atualizar_demonstracoes([(tk, "exterior")], db_path=db_path)
            d = carregar_demonstracao(tk, db_path=db_path)
    except Exception:
        return {}
    e, t = d.get("extras") or {}, d.get("ttm") or {}
    if not e and not t:
        return {}
    sd = lambda a, b: (a / b) if a is not None and b not in (None, 0) else None
    out = {"pl": e.get("pl"), "pvp": e.get("pvp"), "dy_pct": e.get("dy_pct"), "roe": e.get("roe"), "roic": e.get("roic"),
           "margem_liquida": e.get("margem_liquida"), "margem_ebit": e.get("margem_operacional"), "div_pl": e.get("div_pl"),
           "liquidez_corrente": e.get("liquidez_corrente"), "lpa": e.get("lpa"), "vpa": e.get("vpa"),
           "cresc_lucro_yoy": e.get("eps_growth_yoy"), "cresc_receita_yoy": e.get("rev_growth_yoy"),
           "fonte": e.get("fonte") or t.get("fonte") or "TradingView EUA (SEC)", "moeda": "USD"}
    if out["vpa"] is None and e.get("pvp") and e.get("close"):
        out["vpa"] = e["close"] / e["pvp"]
    if out["lpa"] and out["vpa"] and out["lpa"] > 0 and out["vpa"] > 0:
        out["graham_vi"] = round((22.5 * out["lpa"] * out["vpa"]) ** 0.5, 2)
    p_ref = e.get("close")
    if out.get("dy_pct") is not None and p_ref:
        out["preco_teto_bazin"] = round(out["dy_pct"] / 100 * p_ref / 0.06, 2)
    return {k: v for k, v in out.items() if v is not None}


def raio_x_ativo_completo(ticker: str, db_path: str | None = None) -> dict:
    """Raio-X individual completo de qualquer ativo da B3 (não exige estar na carteira)."""
    tk = ticker.strip().upper()
    with conectar(db_path) as conn:
        ativo = conn.execute("SELECT * FROM mercado_ativos WHERE ticker = ?", (tk,)).fetchone()
        cot = conn.execute("SELECT * FROM mercado_cotacoes WHERE ticker = ? ORDER BY data_ref DESC LIMIT 1", (tk,)).fetchone()
        fund_hist = [dict(r) for r in conn.execute("SELECT * FROM mercado_fundamentos_historicos WHERE ticker = ? ORDER BY data_ref DESC LIMIT 12", (tk,)).fetchall()]
        div_hist = [dict(r) for r in conn.execute("SELECT * FROM mercado_dividendos_historicos WHERE ticker = ? ORDER BY data_ref DESC LIMIT 12", (tk,)).fetchall()]
        provs = [dict(r) for r in conn.execute("SELECT tipo_evento, valor_por_ativo, data_com, data_ex, data_pagamento, status_pagamento FROM proventos WHERE UPPER(ticker) = ? AND status != 'CANCELADO' ORDER BY COALESCE(data_pagamento, data_ex, data_com) DESC LIMIT 20", (tk,)).fetchall()]
        precos = [dict(r) for r in conn.execute("SELECT data, fechamento, volume FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data DESC LIMIT 90", (tk,)).fetchall()]
        noticias = [dict(r) for r in conn.execute("SELECT titulo, fonte, publicado_em, direcao, link FROM noticias WHERE UPPER(ticker) = ? ORDER BY publicado_ts DESC LIMIT 10", (tk,)).fetchall()]
        docs = [dict(r) for r in conn.execute("SELECT * FROM documentos WHERE UPPER(ticker) = ? ORDER BY id DESC LIMIT 5", (tk,)).fetchall()]
        alertas = [dict(r) for r in conn.execute("SELECT tipo, titulo, mensagem, criado_em FROM alertas_disparos WHERE UPPER(ticker) = ? ORDER BY id DESC LIMIT 10", (tk,)).fetchall()]
        sinais = [json.loads(r["contexto_json"] or "{}") for r in conn.execute("SELECT contexto_json FROM mercado_sinais WHERE ticker = ? ORDER BY data_ref DESC LIMIT 10", (tk,)).fetchall()]
        fav = conn.execute("SELECT 1 FROM mercado_favoritos WHERE ticker = ?", (tk,)).fetchone() is not None
        na_cart = conn.execute("SELECT 1 FROM ativos WHERE UPPER(ticker) = ?", (tk,)).fetchone() is not None

    pa = None
    try:
        from preco import preco_atual, tipo_ativo
        pa = preco_atual(tk, esperar=True)        # qualquer ativo, na carteira ou não: busca na hora
        tipo = tipo_ativo(tk)
    except Exception:
        tipo = None
    if not ativo and not cot and not precos and not pa:
        return {"ok": False, "erro": f"Não achamos cotação para {tk} em nenhuma fonte (B3, Binance, TradingView). Confira o código."}

    classe_tipo = {"cripto": "cripto", "exterior": "exterior"}.get(tipo or "", "acao_br")
    a_dict = dict(ativo) if ativo else {"ticker": tk, "nome_comercial": tk, "classe": classe_tipo, "setor": "Geral"}
    if not ativo and na_cart:
        with conectar(db_path) as conn:
            r = conn.execute("SELECT nome, classe, setor FROM ativos WHERE UPPER(ticker) = ? LIMIT 1", (tk,)).fetchone()
        if r:
            a_dict.update(nome_comercial=r["nome"] or tk, classe=r["classe"] or classe_tipo, setor=r["setor"] or "Geral")
    c_dict = dict(cot) if cot else {}
    if pa:
        # o preço da tela é um só: o campo antigo "fonte" da varredura sai para não contradizer preco_fonte
        c_dict.pop("fonte", None)
        c_dict.update(preco=pa["preco"], variacao_pct=pa["variacao_pct"], preco_quando=pa["quando"], preco_fonte=pa["fonte"],
                      moeda=pa.get("moeda"), atraso_min=pa.get("atraso_min"), estado_mercado=pa.get("estado_mercado"),
                      status_preco=pa.get("status_preco"), ao_vivo=pa.get("ao_vivo"), tipo=pa.get("tipo"))
    f_atual = dict(fund_hist[0]) if fund_hist else {}
    p_ref = float(cot["preco"]) if cot and cot["preco"] else None   # preço com que a varredura calculou os índices
    if not f_atual and (tipo == "exterior" or a_dict.get("classe") == "exterior"):
        f_atual = _indicadores_exterior(tk, db_path)
    if f_atual and c_dict.get("preco"):
        f_atual = indicadores_no_preco(f_atual, float(c_dict["preco"]), p_ref)

    lentes = cruzar_lentes_empresa(tk, db_path=db_path)
    concorrentes = comparar_concorrentes(tk, db_path=db_path) if ativo else {"ok": False}
    trap = detectar_dividend_trap(tk, classe=a_dict.get("classe") or "acao_br", setor=a_dict.get("setor") or "", db_path=db_path)
    selos_rapidos = _avaliar_selos_lobos_rapido({**a_dict, **c_dict, **f_atual})
    if not f_atual:   # sem nenhum indicador de mercado: "não avaliado", nunca "reprovado"
        selos_rapidos = {k: None for k in selos_rapidos}

    return {
        "ok": True,
        "ticker": tk,
        "na_carteira": na_cart,
        "favorito": fav,
        "visao_geral": a_dict,
        "cotacao_atual": c_dict,
        "indicadores_atuais": f_atual,
        "historico_fundamentalista": fund_hist,
        "dividendos": {
            "serie_historica": div_hist,
            "proventos_registrados": provs,
            "dividend_trap": trap,
        },
        "valuation": {
            "graham_vi": f_atual.get("graham_vi"),
            "graham_margem_pct": f_atual.get("graham_margem_pct"),
            "preco_teto_bazin": f_atual.get("preco_teto_bazin"),
            "margem_bazin_pct": f_atual.get("margem_bazin_pct"),
        },
        "lente_dos_lobos": {
            "selos_mercado": selos_rapidos,
            "cruzamento_detalhado": lentes,
        },
        "comparacao_setorial_e_concorrentes": concorrentes,
        "tecnica_resumo": {
            "rsi14": c_dict.get("rsi14"),
            "sma50": c_dict.get("sma50"),
            "sma200": c_dict.get("sma200"),
            "maxima_52s": c_dict.get("maxima_52s"),
            "minima_52s": c_dict.get("minima_52s"),
            "volatilidade_d": c_dict.get("volatilidade_d"),
            "serie_precos": list(reversed(precos)),
        },
        "noticias": noticias,
        "fatos_relevantes": docs,
        "alertas": alertas,
        "descobertas_recentes": sinais,
    }
