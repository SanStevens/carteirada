"""Consolidação da carteira e ponte para o Motor Quantitativo + Lente dos Lobos 2.0."""
import math
from db import conectar
from identidade import enriquecer_ativo
from renda_fixa import avaliar_renda_fixa
from quant import concentracao_multidimensional, markowitz_carteira, retornos_simples
from dados import carregar_serie_precos, registrar_snapshot_patrimonio
from lobos_v2 import filosofias_qualitativas

CLASSES_ROTULO = {
    "acao_br": "Ações Brasil",
    "fii": "FIIs / Fiagros",
    "renda_fixa": "Renda Fixa",
    "exterior": "Exterior / Dólar",
    "cripto": "Cripto",
}


def _tem_extrato(db_path=None) -> bool:
    try:
        with conectar(db_path) as c:
            return c.execute("SELECT 1 FROM movimentacoes LIMIT 1").fetchone() is not None
    except Exception:
        return False


def carregar_macro_dict(db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT * FROM macro").fetchall()
    return {r["chave"]: dict(r) for r in rows}


def consolidar_carteira(db_path: str | None = None, salvar_snapshot: bool = False) -> dict:
    macro = carregar_macro_dict(db_path=db_path)
    selic = float((macro.get("selic") or {}).get("valor") or 12.0)
    ipca = float((macro.get("ipca_12m") or {}).get("valor") or 4.5)
    usd_brl = float((macro.get("usd_brl") or {}).get("valor") or 5.5)

    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*, c.preco_publico, c.variacao_pct, c.moeda, c.fonte_publica,
                   c.horario_publico, c.preco_api, c.fonte_api, c.horario_api
            FROM ativos a
            LEFT JOIN cotacoes c ON UPPER(a.ticker) = UPPER(c.ticker)
            ORDER BY a.classe, a.ticker
            """
        ).fetchall()

    itens = []
    total_atual = 0.0
    total_investido = 0.0
    por_classe = {}
    por_setor = {}
    tem_exemplos = False

    for r in rows:
        d = enriquecer_ativo(dict(r), db_path=db_path)
        if d["exemplo"]:
            tem_exemplos = True
        qtd = float(d["quantidade"] or 0)
        pm = float(d["preco_medio"] or 0)
        investido = qtd * pm

        if d["classe"] == "renda_fixa":
            rf = avaliar_renda_fixa(
                capital_investido=investido,
                indexador=d.get("indexador") or "PRE",
                taxa_anual=float(d.get("taxa_anual") or 0),
                selic_aa=selic,
                ipca_12m=ipca,
                data_aplicacao=d.get("data_aplicacao") or "",
                data_vencimento=d.get("data_vencimento") or "",
                cupom_anual=float(d.get("cupom_anual") or 0),
                frequencia_cupom=int(d.get("frequencia_cupom") or 0),
                db_path=db_path,
            )
            valor_atual = rf["valor_curva"]
            preco_usado = (valor_atual / qtd) if qtd > 0 else valor_atual
            d["taxa_estimada_aa"] = rf["taxa_efetiva_aa"]
            d["preco_referencia"] = round(preco_usado, 2)
            d["origem_preco"] = f"Curva RF ({rf['indexador']} · {rf['status']})"
            d["renda_fixa_detalhe"] = rf
            d["status_preco"] = rf["status"]
        else:
            moeda = (d.get("moeda") or d.get("moeda_canonica") or "BRL").upper()
            mult = usd_brl if moeda == "USD" else 1.0
            if d["preco_api"] is not None:
                preco_usado = float(d["preco_api"]) * mult
                d["origem_preco"] = d["fonte_api"] or "Sua API"
                d["status_preco"] = "OBSERVADO"
            elif d["preco_publico"] is not None:
                preco_usado = float(d["preco_publico"]) * mult
                d["origem_preco"] = d["fonte_publica"] or "Fonte pública"
                d["status_preco"] = "OBSERVADO"
            else:
                preco_usado = pm
                d["origem_preco"] = "Sem cotação (usando preço médio)"
                d["status_preco"] = "INDISPONIVEL"
            valor_atual = qtd * preco_usado
            d["preco_referencia"] = round(preco_usado, 2)
            d["taxa_estimada_aa"] = None
            d["renda_fixa_detalhe"] = None

        lucro_rs = valor_atual - investido
        lucro_pct = (lucro_rs / investido * 100.0) if investido > 0 else 0.0

        d["investido"] = round(investido, 2)
        d["valor_atual"] = round(valor_atual, 2)
        d["lucro_rs"] = round(lucro_rs, 2)
        d["lucro_pct"] = round(lucro_pct, 2)
        d["classe_rotulo"] = CLASSES_ROTULO.get(d["classe"], d["classe"])

        total_atual += valor_atual
        total_investido += investido
        por_classe[d["classe"]] = por_classe.get(d["classe"], 0.0) + valor_atual
        por_setor[d["setor_nome"]] = por_setor.get(d["setor_nome"], 0.0) + valor_atual
        itens.append(d)

    for it in itens:
        it["peso_pct"] = round((it["valor_atual"] / total_atual * 100.0), 2) if total_atual > 0 else 0.0

    # Concentracao multidimensional (ativo, emissor agrupando PETR3+PETR4, setor canonico, classe)
    conc = concentracao_multidimensional(itens)
    hhi_emissor = conc["por_emissor"]["hhi"]
    nivel_conc = conc["por_emissor"]["diagnostico"]

    maior_ativo = max(itens, key=lambda x: x["peso_pct"]) if itens else None
    classes_lista = [
        {
            "classe": k,
            "rotulo": CLASSES_ROTULO.get(k, k),
            "valor": round(v, 2),
            "peso_pct": round((v / total_atual * 100.0), 2) if total_atual > 0 else 0.0,
        }
        for k, v in sorted(por_classe.items(), key=lambda kv: kv[1], reverse=True)
    ]

    alertas = []
    if maior_ativo and maior_ativo["peso_pct"] >= 25:
        alertas.append(
            f"Concentração alta em {maior_ativo['ticker']} ({maior_ativo['peso_pct']:.1f}% da carteira)."
        )
    for grp in conc["emissores_agrupados"]:
        if grp["peso_pct"] >= 20:
            alertas.append(
                f"Exposição combinada no mesmo emissor ({', '.join(grp['tickers'])}): {grp['peso_pct']:.1f}% da carteira."
            )
    rv_pct = sum(c["peso_pct"] for c in classes_lista if c["classe"] in ("acao_br", "fii", "cripto"))
    rf_pct = sum(c["peso_pct"] for c in classes_lista if c["classe"] == "renda_fixa")
    ext_pct = sum(c["peso_pct"] for c in classes_lista if c["classe"] == "exterior")

    if ext_pct < 5 and total_atual > 0:
        alertas.append("Quase sem proteção em dólar/exterior (< 5% da carteira).")
    if rf_pct < 15 and total_atual > 0:
        alertas.append("Pouca Renda Fixa para amortecer quedas fortes (< 15% da carteira).")
    if rv_pct > 75:
        alertas.append(f"Alta exposição à renda variável ({rv_pct:.1f}%): oscilações fortes em crises.")

    # Markowitz real (covariancia / correlacao / contribuicao ao risco) sobre historico disponivel
    mk_real = _calcular_markowitz_carteira(itens, db_path=db_path)

    if salvar_snapshot and total_atual > 0:
        try:
            registrar_snapshot_patrimonio(
                total_atual,
                total_investido,
                {"qtd_ativos": len(itens), "hhi_emissor": hhi_emissor,
                 # posição por papel: permite medir a rentabilidade dia a dia sem confundir aporte com ganho
                 "posicoes": {i["ticker"]: [i.get("quantidade"), round(i.get("valor_atual") or 0.0, 2)] for i in itens}},
                db_path=db_path,
            )
        except Exception:
            pass

    return {
        "resumo": {
            "total_atual": round(total_atual, 2),
            "total_investido": round(total_investido, 2),
            "lucro_rs": round(total_atual - total_investido, 2),
            "lucro_pct": round(((total_atual - total_investido) / total_investido * 100.0), 2)
            if total_investido > 0
            else 0.0,
            "qtd_ativos": len(itens),
            "tem_exemplos": tem_exemplos,
            # o extrato serve para trocar a carteira de exemplo e também para montar uma carteira que ainda está vazia
            "tem_extrato": _tem_extrato(db_path) if (tem_exemplos or not itens) else False,
        },
        "markowitz": {
            "hhi": round(hhi_emissor, 0),
            "hhi_por_ativo": conc["por_ativo"]["hhi"],
            "hhi_por_emissor": conc["por_emissor"]["hhi"],
            "hhi_por_setor": conc["por_setor"]["hhi"],
            "hhi_por_classe": conc["por_classe"]["hhi"],
            "n_efetivo_emissores": conc["por_emissor"]["n_efetivo"],
            "emissores_agrupados": conc["emissores_agrupados"],
            "diagnostico": nivel_conc,
            "maior_ativo": maior_ativo["ticker"] if maior_ativo else None,
            "maior_peso_pct": maior_ativo["peso_pct"] if maior_ativo else 0.0,
            "classes": classes_lista,
            "alertas": alertas,
            "media_variancia": mk_real,
        },
        "itens": itens,
        "macro": macro,
    }


def _calcular_markowitz_carteira(itens: list[dict], db_path: str | None = None) -> dict:
    """Alinha retornos históricos reais dos ativos de RV e calcula Markowitz."""
    rv = [it for it in itens if it["classe"] != "renda_fixa" and float(it.get("valor_atual") or 0) > 0]
    if len(rv) < 2:
        return {"status": "INDISPONIVEL", "motivo": "Necessário ao menos 2 ativos de renda variável com histórico."}

    mapas = {}
    for it in rv:
        tk = it["ticker"].upper()
        pts = carregar_serie_precos(tk, dias=260, db_path=db_path)
        if len(pts) >= 20:
            mapas[tk] = {p["data"]: p["preco"] for p in pts}

    tks = [it["ticker"].upper() for it in rv if it["ticker"].upper() in mapas]
    if len(tks) < 2:
        return {"status": "INDISPONIVEL", "motivo": "Menos de 2 ativos possuem série histórica suficiente (≥ 20 pregões)."}

    datas_comuns = sorted(set.intersection(*(set(mapas[tk].keys()) for tk in tks)))
    if len(datas_comuns) < 15:
        return {"status": "INDISPONIVEL", "motivo": f"Apenas {len(datas_comuns)} datas comuns entre os ativos."}

    series_ret = []
    pesos = []
    val_map = {it["ticker"].upper(): float(it["valor_atual"]) for it in rv}
    for tk in tks:
        pxs = [mapas[tk][d] for d in datas_comuns]
        series_ret.append(retornos_simples(pxs))
        pesos.append(val_map[tk])

    return markowitz_carteira(tks, pesos, series_ret)


def lentes_lobos() -> list[dict]:
    matematicas = [
        {
            "id": "graham",
            "autor": "Benjamin Graham",
            "tipo": "matematica",
            "nome": "Preço Justo, NCAV & Critérios Defensivos",
            "formula": "VI = √(22,5 × LPA × VPA)  |  MS = (VI − Preço) / VI",
            "o_que_mede": "Desconto frente ao lucro e patrimônio histórico, liquidez corrente e ativos líquidos.",
            "onde_falha": "Inadequada para empresas com prejuízo, PL negativo, alto crescimento sem lucro ou FIIs.",
        },
        {
            "id": "buffett",
            "autor": "Warren Buffett",
            "tipo": "matematica",
            "nome": "Owner Earnings, ROIC & Conversão em Caixa",
            "formula": "OE = LL + D&A − Capex_manutenção − ΔCG  ≈  FCO − |Capex|",
            "o_que_mede": "Geração real de caixa livre, retorno sobre capital investido e consistência operacional.",
            "onde_falha": "Capex de manutenção raramente vem segregado; ROIC alto isolado não garante vantagem durável.",
        },
        {
            "id": "piotroski",
            "autor": "Joseph Piotroski",
            "tipo": "matematica",
            "nome": "F-Score (9 Critérios Contábeis)",
            "formula": "Lucratividade (4) + Alavancagem/Liquidez (3) + Eficiência (2)",
            "o_que_mede": "Separa empresas baratas com fundamentos melhorando de armadilhas de valor (value traps).",
            "onde_falha": "Baseado em balanços passados; dados ausentes ficam como INDISPONÍVEL e nunca geram zero.",
        },
        {
            "id": "altman",
            "autor": "Edward Altman",
            "tipo": "matematica",
            "nome": "Z-Score (Estresse Financeiro)",
            "formula": "1,2·X1 + 1,4·X2 + 3,3·X3 + 0,6·X4 + 1,0·X5",
            "o_que_mede": "Sinaliza solidez ou fragilidade estrutural de balanço em empresas não financeiras.",
            "onde_falha": "Não se aplica a bancos, seguradoras nem FIIs; não equivale a probabilidade % de falência.",
        },
        {
            "id": "markowitz",
            "autor": "Harry Markowitz",
            "tipo": "matematica",
            "nome": "Média-Variância, Correlação & Fronteira Eficiente",
            "formula": "E(Rp) = wᵀμ  |  σp² = wᵀΣw  |  HHI independente",
            "o_que_mede": "Volatilidade conjunta, benefício real da diversificação e contribuição ao risco de cada ativo.",
            "onde_falha": "Em pânicos extremos (2008, Covid 2020), correlações disparam e ativos caem juntos.",
        },
        {
            "id": "greenblatt",
            "autor": "Joel Greenblatt",
            "tipo": "matematica",
            "nome": "Magic Formula (Earnings Yield + ROIC)",
            "formula": "EY = EBIT / Enterprise Value  |  ROIC",
            "o_que_mede": "Combina empresas boas (alto retorno sobre capital) com preço barato (alto EBIT/EV).",
            "onde_falha": "Exclui bancos/seguradoras; empresas cíclicas no topo do ciclo parecem artificialmente baratas.",
        },
        {
            "id": "lynch",
            "autor": "Peter Lynch",
            "tipo": "matematica",
            "nome": "PEG Ratio (Preço vs Crescimento)",
            "formula": "PEG = (P/L) / Crescimento_Anual_LPA(%)",
            "o_que_mede": "Relaciona o múltiplo pago ao ritmo de expansão dos lucros.",
            "onde_falha": "Inaplicável para empresas com prejuízo ou crescimento negativo; sensível a ciclos curtos.",
        },
        {
            "id": "bazin",
            "autor": "Décio Bazin",
            "tipo": "matematica",
            "nome": "Preço-Teto por Dividendos (6%)",
            "formula": "Preço-Teto = Dividendo_Anual_por_Ação / 0,06",
            "o_que_mede": "Teto de preço para obter ao menos 6% ao ano em dividendos.",
            "onde_falha": "Dividendos extraordinários ou não recorrentes distorcem o preço-teto.",
        },
    ]
    return matematicas + [
        {
            "id": q["id"],
            "autor": q["autor"],
            "tipo": q["tipo"],
            "nome": q["nome"],
            "formula": f"Filosofia qualitativa ({q['referencia']})",
            "o_que_mede": q["foco"],
            "onde_falha": q["como_observar"],
        }
        for q in filosofias_qualitativas()
    ]


def calcular_graham(lpa: float, vpa: float, preco: float) -> dict:
    if lpa <= 0 or vpa <= 0:
        return {
            "valido": False,
            "motivo": "LPA e VPA precisam ser positivos para a fórmula de Graham.",
        }
    vi = math.sqrt(22.5 * lpa * vpa)
    margem = ((vi - preco) / vi * 100.0) if (preco > 0 and vi > 0) else 0.0
    return {
        "valido": True,
        "valor_intrinseco": round(vi, 2),
        "margem_seguranca_pct": round(margem, 2),
        "leitura": (
            "Desconto relevante pela fórmula clássica (conferir qualidade, caixa e dívida)."
            if margem >= 25
            else "Próximo ou acima do valor estimado por Graham."
        ),
        "como_calculamos": {
            "formula": "VI = √(22,5 × LPA × VPA)  |  Margem = (VI − Preço) / VI × 100",
            "substituicao": f"VI = √(22,5 × {lpa:.2f} × {vpa:.2f}) = {vi:.2f}",
        },
    }
