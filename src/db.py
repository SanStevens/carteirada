"""Camada SQLite do Carteirada V2.0 com migrações versionadas e não destrutivas."""
import contextlib
import os
import sqlite3
from datetime import datetime, timezone, timedelta

BRT = timezone(timedelta(hours=-3))
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("CARTEIRADA_DB_PATH") or os.path.join(BASE_DIR, "data", "carteirada.db")


def get_db_path() -> str:
    return os.environ.get("CARTEIRADA_DB_PATH") or DB_PATH


def set_db_path(path: str) -> None:
    global DB_PATH
    DB_PATH = path


def agora_iso() -> str:
    return datetime.now(BRT).strftime("%Y-%m-%d %H:%M:%S")


def hoje_iso() -> str:
    return datetime.now(BRT).strftime("%Y-%m-%d")


_WAL_FEITO: set = set()


@contextlib.contextmanager
def conectar(db_path: str | None = None):
    target = db_path or get_db_path()
    primeira = target not in _WAL_FEITO
    if primeira:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    conn = sqlite3.connect(target, timeout=20)
    conn.row_factory = sqlite3.Row
    if primeira:   # WAL fica gravado no arquivo: basta uma vez por banco, não a cada conexão
        conn.execute("PRAGMA journal_mode=WAL")
        _WAL_FEITO.add(target)
        # colunas que o imposto lê: banco antigo aberto por um caminho que não passou pelo init_db não pode quebrar a conta
        cols = _colunas_existentes(conn, "movimentacoes")
        if cols:
            for col, defin in (("instituicao", "TEXT DEFAULT ''"), ("custos", "REAL DEFAULT 0"), ("opcao", "TEXT DEFAULT ''")):
                if col not in cols:
                    conn.execute(f"ALTER TABLE movimentacoes ADD COLUMN {col} {defin}")
            conn.commit()
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _colunas_existentes(conn: sqlite3.Connection, tabela: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({tabela})").fetchall()
    return {r["name"] for r in rows}


# negócios com opções do extrato de Negociação. Ficam fora de movimentacoes para não virarem posição da carteira (cotação,
# rentabilidade, proventos): só o imposto lê esta tabela.
SQL_OPCOES_NEGOCIOS = """CREATE TABLE IF NOT EXISTS opcoes_negocios (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL, data TEXT NOT NULL, tipo TEXT NOT NULL,
    quantidade REAL NOT NULL, preco_unitario REAL NOT NULL DEFAULT 0, vencimento TEXT DEFAULT '', instituicao TEXT DEFAULT '',
    custos REAL DEFAULT 0, observacao TEXT DEFAULT '', criado_em TEXT NOT NULL)"""


def _garantir_coluna(conn: sqlite3.Connection, tabela: str, coluna: str, definicao: str) -> None:
    if coluna not in _colunas_existentes(conn, tabela):
        conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")


def _migrar_v2(conn: sqlite3.Connection) -> None:
    """Migrações incrementais e idempotentes da V1 para a V2.0 (nunca destrutivas)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            versao INTEGER PRIMARY KEY,
            descricao TEXT NOT NULL,
            aplicada_em TEXT NOT NULL
        )
        """
    )
    aplicadas = {
        r["versao"] for r in conn.execute("SELECT versao FROM schema_migrations").fetchall()
    }
    now = agora_iso()

    if 1 not in aplicadas:
        # Expansao nao destrutiva de ativos (renda fixa + identidade + datas)
        _garantir_coluna(conn, "ativos", "data_aplicacao", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "ativos", "data_vencimento", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "ativos", "cupom_anual", "REAL DEFAULT 0")
        _garantir_coluna(conn, "ativos", "frequencia_cupom", "INTEGER DEFAULT 0")
        _garantir_coluna(conn, "ativos", "moeda_compra", "TEXT DEFAULT 'BRL'")
        _garantir_coluna(conn, "ativos", "ativo_id", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "ativos", "emissor_id", "TEXT DEFAULT ''")

        # Expansao nao destrutiva de noticias (datas parseadas + NLP contextual)
        _garantir_coluna(conn, "noticias", "publicado_ts", "INTEGER DEFAULT 0")
        _garantir_coluna(conn, "noticias", "publicado_iso_brt", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "noticias", "evento_tipo", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "noticias", "direcao", "TEXT DEFAULT 'neutro'")
        _garantir_coluna(conn, "noticias", "novidade_score", "REAL DEFAULT 1.0")
        _garantir_coluna(conn, "noticias", "entidades", "TEXT DEFAULT '[]'")
        _garantir_coluna(conn, "noticias", "is_republicacao", "INTEGER DEFAULT 0")
        _garantir_coluna(conn, "noticias", "fonte_original", "TEXT DEFAULT ''")

        # Novas tabelas do nucleo V2.0
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS ativos_catalogo (
                ativo_id TEXT PRIMARY KEY,
                ticker TEXT NOT NULL,
                emissor_id TEXT NOT NULL,
                companhia TEXT NOT NULL,
                cnpj TEXT DEFAULT '',
                codigo_cvm TEXT DEFAULT '',
                bolsa TEXT DEFAULT '',
                pais TEXT DEFAULT 'BR',
                moeda TEXT DEFAULT 'BRL',
                classe TEXT NOT NULL,
                setor_id TEXT NOT NULL,
                setor_nome TEXT NOT NULL,
                subsetor TEXT DEFAULT '',
                segmento TEXT DEFAULT '',
                categoria_operacional TEXT DEFAULT '',
                eh_financeiro INTEGER NOT NULL DEFAULT 0,
                confirmacao_adicional INTEGER NOT NULL DEFAULT 0,
                fonte_classificacao TEXT DEFAULT '',
                data_classificacao TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_catalogo_ticker ON ativos_catalogo(ticker);
            CREATE INDEX IF NOT EXISTS idx_catalogo_emissor ON ativos_catalogo(emissor_id);

            CREATE TABLE IF NOT EXISTS precos_historicos (
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                abertura REAL,
                maxima REAL,
                minima REAL,
                fechamento REAL NOT NULL,
                fechamento_ajustado REAL,
                volume REAL DEFAULT 0,
                moeda TEXT DEFAULT 'BRL',
                taxa_cambial REAL,
                fonte TEXT DEFAULT '',
                status TEXT DEFAULT 'OBSERVADO',
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (ticker, data)
            );
            CREATE INDEX IF NOT EXISTS idx_ph_ticker_data ON precos_historicos(ticker, data);

            CREATE TABLE IF NOT EXISTS eventos_corporativos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                tipo TEXT NOT NULL,
                valor REAL,
                fator REAL,
                moeda TEXT DEFAULT 'BRL',
                fonte TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL,
                UNIQUE(ticker, data, tipo)
            );
            CREATE INDEX IF NOT EXISTS idx_ev_ticker ON eventos_corporativos(ticker, data);

            CREATE TABLE IF NOT EXISTS movimentacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                tipo TEXT NOT NULL,
                quantidade REAL NOT NULL DEFAULT 0,
                preco_unitario REAL NOT NULL DEFAULT 0,
                valor_total REAL NOT NULL DEFAULT 0,
                moeda TEXT DEFAULT 'BRL',
                observacao TEXT DEFAULT '',
                criado_em TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_mov_data ON movimentacoes(data);

            CREATE TABLE IF NOT EXISTS snapshots_patrimonio (
                data TEXT PRIMARY KEY,
                valor_total_brl REAL NOT NULL,
                total_investido_brl REAL NOT NULL,
                detalhe_json TEXT DEFAULT '{}',
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS demonstracoes (
                ticker TEXT NOT NULL,
                periodo TEXT NOT NULL,
                tipo_periodo TEXT NOT NULL DEFAULT 'ttm',
                data_referencia TEXT DEFAULT '',
                moeda TEXT DEFAULT 'BRL',
                receita REAL,
                lucro_bruto REAL,
                ebit REAL,
                lucro_liquido REAL,
                fco REAL,
                capex REAL,
                depreciacao REAL,
                ativo_total REAL,
                ativo_circulante REAL,
                passivo_circulante REAL,
                passivo_total REAL,
                divida_total REAL,
                divida_lp REAL,
                caixa REAL,
                patrimonio_liquido REAL,
                lucros_retidos REAL,
                acoes_emitidas REAL,
                dividendos_pagos REAL,
                valor_mercado REAL,
                fonte TEXT DEFAULT '',
                status TEXT DEFAULT 'OBSERVADO',
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (ticker, periodo, tipo_periodo)
            );

            CREATE TABLE IF NOT EXISTS macro_historico (
                chave TEXT NOT NULL,
                data TEXT NOT NULL,
                valor REAL NOT NULL,
                unidade TEXT DEFAULT '',
                fonte TEXT DEFAULT '',
                status TEXT DEFAULT 'OBSERVADO',
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (chave, data)
            );
            CREATE INDEX IF NOT EXISTS idx_mh_chave_data ON macro_historico(chave, data);

            CREATE TABLE IF NOT EXISTS sensibilidades_cache (
                ticker TEXT NOT NULL,
                janela_dias INTEGER NOT NULL,
                json_resultado TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                PRIMARY KEY (ticker, janela_dias)
            );

            CREATE TABLE IF NOT EXISTS rotinas_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                processo TEXT NOT NULL,
                status TEXT NOT NULL,
                inicio_em TEXT NOT NULL,
                fim_em TEXT DEFAULT '',
                duracao_ms INTEGER DEFAULT 0,
                detalhe TEXT DEFAULT '',
                erro TEXT DEFAULT ''
            );
            """
        )

        conn.execute(
            "INSERT INTO schema_migrations (versao, descricao, aplicada_em) VALUES (1, ?, ?)",
            ("Migracao V2.0: catalogo, historico OHLCV, eventos, demonstracoes, macro historico, NLP noticias e RF", now),
        )

    if 2 not in aplicadas:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS proventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ativo_id TEXT NOT NULL,
                ticker TEXT NOT NULL,
                emissor_id TEXT NOT NULL,
                tipo_evento TEXT NOT NULL,
                data_anuncio TEXT DEFAULT '',
                data_com TEXT DEFAULT '',
                data_ex TEXT DEFAULT '',
                data_pagamento TEXT DEFAULT '',
                valor_por_ativo REAL NOT NULL DEFAULT 0,
                moeda TEXT NOT NULL DEFAULT 'BRL',
                valor_bruto REAL DEFAULT 0,
                valor_liquido REAL DEFAULT 0,
                imposto_retido REAL DEFAULT 0,
                quantidade_elegivel REAL,
                status TEXT NOT NULL DEFAULT 'ANUNCIADO',
                recorrencia TEXT NOT NULL DEFAULT 'RECORRENTE',
                fonte TEXT DEFAULT '',
                url_documento TEXT DEFAULT '',
                data_referencia TEXT DEFAULT '',
                data_coleta TEXT NOT NULL,
                versao_evento INTEGER NOT NULL DEFAULT 1,
                chave_dedup TEXT NOT NULL UNIQUE
            );
            CREATE INDEX IF NOT EXISTS idx_prov_ticker ON proventos(ticker, data_pagamento);
            CREATE INDEX IF NOT EXISTS idx_prov_data_com ON proventos(data_com);

            CREATE TABLE IF NOT EXISTS carteiras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'simulada',
                estrategia_id TEXT DEFAULT '',
                capital_inicial REAL NOT NULL DEFAULT 10000.0,
                data_inicial TEXT DEFAULT '',
                politica_aportes TEXT DEFAULT '{}',
                politica_reinvestimento TEXT DEFAULT '{"percentual": 100}',
                politica_rebalanceamento TEXT DEFAULT '{"modo": "pesos_personalizados", "frequencia": "trimestral"}',
                benchmark TEXT NOT NULL DEFAULT 'IBOV',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS carteira_itens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                carteira_id INTEGER NOT NULL,
                ticker TEXT NOT NULL,
                nome TEXT DEFAULT '',
                classe TEXT NOT NULL DEFAULT 'acao_br',
                setor TEXT DEFAULT 'Geral',
                quantidade REAL NOT NULL DEFAULT 0,
                preco_medio REAL NOT NULL DEFAULT 0,
                peso_alvo_pct REAL NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL,
                FOREIGN KEY (carteira_id) REFERENCES carteiras(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_ci_cart ON carteira_itens(carteira_id);

            CREATE TABLE IF NOT EXISTS filtros_salvos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                modulo TEXT NOT NULL,
                nome TEXT NOT NULL,
                criterios_json TEXT NOT NULL,
                ultimo_resultado_json TEXT DEFAULT '[]',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS estudos_graficos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                timeframe TEXT NOT NULL DEFAULT '1D',
                nome TEXT NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'linha_horizontal',
                dados_json TEXT NOT NULL,
                criado_em TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_est_ticker ON estudos_graficos(ticker, timeframe);

            CREATE TABLE IF NOT EXISTS contas_virtuais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                saldo_inicial REAL NOT NULL DEFAULT 100000.0,
                saldo_disponivel REAL NOT NULL DEFAULT 100000.0,
                custo_corretagem REAL NOT NULL DEFAULT 0.0,
                custo_emolumentos_pct REAL NOT NULL DEFAULT 0.03,
                slippage_pct REAL NOT NULL DEFAULT 0.05,
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS operacoes_virtuais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conta_id INTEGER NOT NULL,
                ticker TEXT NOT NULL,
                lado TEXT NOT NULL,
                tipo_ordem TEXT NOT NULL DEFAULT 'mercado',
                horizonte TEXT NOT NULL DEFAULT 'swing',
                quantidade REAL NOT NULL,
                quantidade_executada REAL NOT NULL DEFAULT 0,
                preco_ordem REAL NOT NULL,
                preco_execucao REAL,
                stop_loss REAL,
                stop_gain REAL,
                trailing_stop_pct REAL,
                custo_total REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ABERTA',
                resultado_realizado REAL DEFAULT 0,
                estrategia_nota TEXT DEFAULT '',
                criado_em TEXT NOT NULL,
                fechado_em TEXT DEFAULT '',
                FOREIGN KEY (conta_id) REFERENCES contas_virtuais(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_opv_conta ON operacoes_virtuais(conta_id, status);

            CREATE TABLE IF NOT EXISTS sessoes_replay (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                timeframe TEXT NOT NULL DEFAULT '1D',
                data_inicio TEXT NOT NULL,
                data_fim TEXT NOT NULL,
                indice_atual INTEGER NOT NULL DEFAULT 0,
                capital_inicial REAL NOT NULL DEFAULT 100000.0,
                estado_json TEXT NOT NULL DEFAULT '{}',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alertas_regras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                ticker TEXT DEFAULT '',
                parametros_json TEXT NOT NULL DEFAULT '{}',
                intervalo_min INTEGER NOT NULL DEFAULT 60,
                ativo INTEGER NOT NULL DEFAULT 1,
                ultimo_disparo_em TEXT DEFAULT '',
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alertas_disparos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                regra_id INTEGER,
                tipo TEXT NOT NULL,
                ticker TEXT DEFAULT '',
                titulo TEXT NOT NULL,
                mensagem TEXT NOT NULL,
                severidade TEXT NOT NULL DEFAULT 'info',
                chave_dedup TEXT NOT NULL UNIQUE,
                lido INTEGER NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ald_lido ON alertas_disparos(lido, id DESC);
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (versao, descricao, aplicada_em) VALUES (2, ?, ?)",
            ("Migracao V3.0: proventos, carteiras multiplas, filtros, estudos graficos, trading virtual, replay e alertas", now),
        )

    # Tabelas e colunas V3.1 (idempotente para bancos novos e existentes sem alterar versao base [1, 2])
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS candles_intradiarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            bolsa TEXT NOT NULL DEFAULT 'B3',
            timestamp_utc TEXT NOT NULL,
            timestamp_original TEXT DEFAULT '',
            timezone TEXT NOT NULL DEFAULT 'America/Sao_Paulo',
            timeframe TEXT NOT NULL,
            abertura REAL NOT NULL,
            maxima REAL NOT NULL,
            minima REAL NOT NULL,
            fechamento REAL NOT NULL,
            volume REAL NOT NULL DEFAULT 0,
            fonte TEXT DEFAULT 'CSV Importado',
            atualizado_em TEXT NOT NULL,
            UNIQUE(ticker, bolsa, timestamp_utc, timeframe)
        );
        CREATE INDEX IF NOT EXISTS idx_ci_tk_tf_ts ON candles_intradiarios(ticker, timeframe, timestamp_utc);

        CREATE TABLE IF NOT EXISTS radar_dividendos_cache (
            ticker TEXT PRIMARY KEY,
            nome TEXT DEFAULT '',
            classe TEXT NOT NULL DEFAULT 'acao_br',
            setor_nome TEXT DEFAULT 'Geral',
            dados_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'PENDENTE',
            fonte TEXT DEFAULT '',
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rdc_classe ON radar_dividendos_cache(classe, status);
        """
    )
    cols_prov = {r["name"] for r in conn.execute("PRAGMA table_info(proventos)").fetchall()}
    novas_cols_prov = [
        ("status_direito", "TEXT DEFAULT 'HISTORICO_INSUFICIENTE'"),
        ("status_pagamento", "TEXT DEFAULT 'PAGAMENTO_ANUNCIADO'"),
        ("evidencia_pagamento", "TEXT DEFAULT ''"),
        ("aliquota_ir_pct", "REAL"),
        ("tipo_investidor", "TEXT DEFAULT 'PF'"),
        ("jurisdicao", "TEXT DEFAULT 'BR'"),
        ("fonte_data_com", "TEXT DEFAULT ''"),
        ("fonte_data_ex", "TEXT DEFAULT ''"),
        ("fonte_data_pagamento", "TEXT DEFAULT ''"),
        ("regra_tributaria", "TEXT DEFAULT ''"),
    ]
    for col, ddl in novas_cols_prov:
        if col not in cols_prov:
            conn.execute(f"ALTER TABLE proventos ADD COLUMN {col} {ddl}")

    # Tabelas V3.2: Memoria de Mercado Incremental & Radar Inteligente
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS mercado_ativos (
            ticker TEXT PRIMARY KEY,
            nome_empresarial TEXT DEFAULT '',
            nome_comercial TEXT DEFAULT '',
            classe TEXT NOT NULL DEFAULT 'acao_br',
            subtipo TEXT DEFAULT '',
            setor TEXT DEFAULT 'Geral',
            subsetor TEXT DEFAULT '',
            cnpj TEXT DEFAULT '',
            apelidos TEXT DEFAULT '',
            busca_norm TEXT DEFAULT '',
            status_negociacao TEXT NOT NULL DEFAULT 'ATIVO',
            liquidez_diaria REAL DEFAULT 0,
            primeira_coleta_em TEXT NOT NULL,
            fonte TEXT DEFAULT '',
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ma_classe ON mercado_ativos(classe, status_negociacao);
        CREATE INDEX IF NOT EXISTS idx_ma_setor ON mercado_ativos(setor);
        CREATE INDEX IF NOT EXISTS idx_ma_busca ON mercado_ativos(busca_norm);

        CREATE TABLE IF NOT EXISTS mercado_cotacoes (
            ticker TEXT NOT NULL,
            data_ref TEXT NOT NULL,
            preco REAL NOT NULL,
            variacao_pct REAL DEFAULT 0,
            volume REAL DEFAULT 0,
            volume_relativo REAL,
            market_cap REAL,
            maxima_52s REAL,
            minima_52s REAL,
            perf_1m REAL,
            perf_1a REAL,
            volatilidade_d REAL,
            rsi14 REAL,
            sma50 REAL,
            sma200 REAL,
            fonte TEXT DEFAULT '',
            publicado_em TEXT DEFAULT '',
            coletado_em TEXT NOT NULL,
            PRIMARY KEY (ticker, data_ref)
        );
        CREATE INDEX IF NOT EXISTS idx_mc_data ON mercado_cotacoes(data_ref, ticker);

        CREATE TABLE IF NOT EXISTS mercado_fundamentos_historicos (
            ticker TEXT NOT NULL,
            data_ref TEXT NOT NULL,
            pl REAL,
            pvp REAL,
            dy_pct REAL,
            roe REAL,
            roic REAL,
            margem_liquida REAL,
            margem_ebit REAL,
            div_pl REAL,
            div_ebitda REAL,
            liquidez_corrente REAL,
            lpa REAL,
            vpa REAL,
            cresc_lucro_yoy REAL,
            cresc_receita_yoy REAL,
            ebit_ev REAL,
            fcf REAL,
            graham_vi REAL,
            graham_margem_pct REAL,
            preco_teto_bazin REAL,
            margem_bazin_pct REAL,
            piotroski_pontos INTEGER,
            altman_z REAL,
            fonte TEXT DEFAULT '',
            publicado_em TEXT DEFAULT '',
            coletado_em TEXT NOT NULL,
            PRIMARY KEY (ticker, data_ref)
        );
        CREATE INDEX IF NOT EXISTS idx_mfh_data ON mercado_fundamentos_historicos(data_ref, ticker);

        CREATE TABLE IF NOT EXISTS mercado_dividendos_historicos (
            ticker TEXT NOT NULL,
            data_ref TEXT NOT NULL,
            dy_12m REAL,
            dpa_12m REAL,
            payout_pct REAL,
            cash_payout_pct REAL,
            fonte TEXT DEFAULT '',
            coletado_em TEXT NOT NULL,
            PRIMARY KEY (ticker, data_ref)
        );
        CREATE INDEX IF NOT EXISTS idx_mdh_data ON mercado_dividendos_historicos(data_ref, ticker);

        CREATE TABLE IF NOT EXISTS mercado_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_ref TEXT NOT NULL,
            total_ativos INTEGER NOT NULL DEFAULT 0,
            por_classe_json TEXT NOT NULL DEFAULT '{}',
            com_fundamentos INTEGER NOT NULL DEFAULT 0,
            com_dividendos INTEGER NOT NULL DEFAULT 0,
            com_historico INTEGER NOT NULL DEFAULT 0,
            novos_ativos INTEGER NOT NULL DEFAULT 0,
            alteracoes_detectadas INTEGER NOT NULL DEFAULT 0,
            duracao_ms INTEGER NOT NULL DEFAULT 0,
            fonte TEXT DEFAULT '',
            criado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ms_data ON mercado_snapshots(data_ref DESC, id DESC);

        CREATE TABLE IF NOT EXISTS mercado_rankings (
            data_ref TEXT NOT NULL,
            categoria TEXT NOT NULL,
            ticker TEXT NOT NULL,
            posicao INTEGER NOT NULL,
            valor REAL,
            setor TEXT DEFAULT '',
            PRIMARY KEY (data_ref, categoria, ticker)
        );
        CREATE INDEX IF NOT EXISTS idx_mr_cat ON mercado_rankings(data_ref, categoria, posicao);

        CREATE TABLE IF NOT EXISTS mercado_sinais (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_ref TEXT NOT NULL,
            categoria TEXT NOT NULL,
            subtipo TEXT NOT NULL,
            ticker TEXT NOT NULL,
            titulo TEXT NOT NULL,
            contexto_json TEXT NOT NULL DEFAULT '{}',
            severidade TEXT NOT NULL DEFAULT 'info',
            qualidade_dados TEXT NOT NULL DEFAULT 'OBSERVADO',
            fonte TEXT DEFAULT '',
            criado_em TEXT NOT NULL,
            UNIQUE(data_ref, categoria, subtipo, ticker)
        );
        CREATE INDEX IF NOT EXISTS idx_msig_cat ON mercado_sinais(data_ref DESC, categoria);
        CREATE INDEX IF NOT EXISTS idx_msig_tk ON mercado_sinais(ticker, data_ref DESC);

        CREATE TABLE IF NOT EXISTS mercado_alteracoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_ref TEXT NOT NULL,
            ticker TEXT NOT NULL,
            campo TEXT NOT NULL,
            valor_anterior REAL,
            valor_atual REAL,
            variacao_pct REAL,
            tipo_mudanca TEXT NOT NULL,
            criado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_malt_data ON mercado_alteracoes(data_ref DESC, ticker);

        CREATE TABLE IF NOT EXISTS mercado_eventos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_ref TEXT NOT NULL,
            ticker TEXT NOT NULL,
            tipo TEXT NOT NULL,
            descricao TEXT NOT NULL,
            fonte TEXT DEFAULT '',
            criado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_mev_tk ON mercado_eventos(ticker, data_ref DESC);

        CREATE TABLE IF NOT EXISTS mercado_favoritos (
            ticker TEXT PRIMARY KEY,
            nota TEXT DEFAULT '',
            criado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mercado_visitas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitado_em TEXT NOT NULL
        );
        """
    )
    cols_msig = {r["name"] for r in conn.execute("PRAGMA table_info(mercado_sinais)").fetchall()}
    if "ativo" not in cols_msig:
        conn.execute("ALTER TABLE mercado_sinais ADD COLUMN ativo INTEGER NOT NULL DEFAULT 1")
    if "encerrado_em" not in cols_msig:
        conn.execute("ALTER TABLE mercado_sinais ADD COLUMN encerrado_em TEXT DEFAULT ''")

    # Tabelas V3.3: Editor Visual, Desenhos Ancorados, Workspaces, Canais e Fila Persistente de Alertas
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS estrategias_visuais (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            versao INTEGER NOT NULL DEFAULT 1,
            modelo_base TEXT DEFAULT '',
            universo_json TEXT NOT NULL DEFAULT '{}',
            regra_json TEXT NOT NULL,
            acao_json TEXT NOT NULL DEFAULT '{}',
            parametros_json TEXT NOT NULL DEFAULT '{}',
            resumo_pt TEXT DEFAULT '',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS desenhos_graficos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            timeframe TEXT NOT NULL DEFAULT '1D',
            tipo TEXT NOT NULL,
            nome TEXT DEFAULT '',
            ancoras_json TEXT NOT NULL,
            estilo_json TEXT NOT NULL DEFAULT '{}',
            bloqueado INTEGER NOT NULL DEFAULT 0,
            oculto INTEGER NOT NULL DEFAULT 0,
            regra_vinculada_id INTEGER,
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_des_tk_tf ON desenhos_graficos(ticker, timeframe);

        CREATE TABLE IF NOT EXISTS workspaces_graficos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            layout TEXT NOT NULL DEFAULT '1x1',
            paineis_json TEXT NOT NULL DEFAULT '[]',
            indicadores_json TEXT NOT NULL DEFAULT '[]',
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alertas_canais_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canal TEXT NOT NULL,
            nome TEXT NOT NULL,
            config_publica_json TEXT NOT NULL DEFAULT '{}',
            ativo INTEGER NOT NULL DEFAULT 1,
            modo_validacao TEXT NOT NULL DEFAULT 'SIMULADO',
            ultimo_teste_em TEXT DEFAULT '',
            ultimo_status TEXT DEFAULT '',
            atualizado_em TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alertas_fila_envio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evento_chave TEXT NOT NULL,
            regra_id INTEGER,
            canal TEXT NOT NULL,
            destino TEXT NOT NULL,
            assunto TEXT DEFAULT '',
            corpo_texto TEXT NOT NULL,
            corpo_html TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente',
            tentativas INTEGER NOT NULL DEFAULT 0,
            motivo_falha TEXT DEFAULT '',
            modo_envio TEXT NOT NULL DEFAULT 'SIMULADO',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            UNIQUE(evento_chave, canal, destino)
        );
        CREATE INDEX IF NOT EXISTS idx_afe_status ON alertas_fila_envio(status, criado_em DESC);
        """
    )
    cols_ar = {r["name"] for r in conn.execute("PRAGMA table_info(alertas_regras)").fetchall()}
    for col, ddl in (
        ("regra_visual_json", "TEXT DEFAULT ''"),
        ("canal", "TEXT DEFAULT 'local'"),
        ("destino", "TEXT DEFAULT ''"),
        ("horario_silencioso", "TEXT DEFAULT ''"),
        ("ultimo_estado_bool", "INTEGER DEFAULT 0"),
        ("modo_disparo", "TEXT DEFAULT 'transicao'"),
    ):
        if col not in cols_ar:
            conn.execute(f"ALTER TABLE alertas_regras ADD COLUMN {col} {ddl}")


# Várias consultas filtram por UPPER(ticker) = ?. Sem índice na expressão o SQLite varre a tabela inteira a
# cada papel (com 1.700 papéis, minutos). Índice na própria expressão: as consultas usam índice sem mudar.
_INDICES_UPPER = {
    "precos_historicos": "UPPER(ticker), data", "proventos": "UPPER(ticker)", "demonstracoes": "UPPER(ticker)",
    "eventos_corporativos": "UPPER(ticker)", "fundamentos": "UPPER(ticker)", "ativos": "UPPER(ticker)",
    "movimentacoes": "UPPER(ticker), data", "desenhos_graficos": "UPPER(ticker)", "noticias": "UPPER(ticker)",
    "mercado_sinais": "UPPER(ticker)", "mercado_fundamentos_historicos": "UPPER(ticker)", "mercado_favoritos": "UPPER(ticker)",
    "mercado_dividendos_historicos": "UPPER(ticker)", "mercado_cotacoes": "UPPER(ticker)", "mercado_ativos": "UPPER(ticker)",
    "estudos_graficos": "UPPER(ticker)", "documentos": "UPPER(ticker)", "candles_intradiarios": "UPPER(ticker)",
    "alertas_disparos": "UPPER(ticker)",
}


def _indices_upper(conn: sqlite3.Connection) -> None:
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for t, cols in _INDICES_UPPER.items():
        if t not in tabelas:
            continue
        colunas = {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
        if "ticker" not in colunas or ("data" in cols and "data" not in colunas):
            continue
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_up_{t} ON {t}({cols})")


def init_db(db_path: str | None = None, popular_exemplos: bool = True) -> None:
    with conectar(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS ativos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                nome TEXT NOT NULL,
                classe TEXT NOT NULL,
                setor TEXT NOT NULL DEFAULT 'Geral',
                quantidade REAL NOT NULL DEFAULT 1,
                preco_medio REAL NOT NULL DEFAULT 0,
                indexador TEXT DEFAULT '',
                taxa_anual REAL DEFAULT 0,
                exemplo INTEGER NOT NULL DEFAULT 0,
                criado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS cotacoes (
                ticker TEXT PRIMARY KEY,
                preco_publico REAL,
                variacao_pct REAL,
                moeda TEXT DEFAULT 'BRL',
                fonte_publica TEXT DEFAULT '',
                horario_publico TEXT DEFAULT '',
                preco_api REAL,
                fonte_api TEXT DEFAULT '',
                horario_api TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS macro (
                chave TEXT PRIMARY KEY,
                rotulo TEXT NOT NULL,
                valor REAL,
                unidade TEXT DEFAULT '',
                variacao_pct REAL,
                fonte TEXT DEFAULT '',
                horario TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS noticias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                titulo_norm TEXT NOT NULL UNIQUE,
                link TEXT NOT NULL,
                fonte TEXT DEFAULT '',
                publicado_em TEXT DEFAULT '',
                categoria TEXT DEFAULT 'mundo',
                ticker TEXT DEFAULT '',
                temas TEXT DEFAULT '[]',
                coletado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS config (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS fundamentos (
                ticker TEXT PRIMARY KEY,
                preco REAL,
                pl REAL,
                pvp REAL,
                roe REAL,
                roic REAL,
                lpa REAL,
                vpa REAL,
                div_pl REAL,
                graham_vi REAL,
                graham_margem_pct REAL,
                fonte TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                titulo TEXT NOT NULL,
                url TEXT DEFAULT '',
                alertas TEXT DEFAULT '[]',
                trecho TEXT DEFAULT '',
                paginas INTEGER DEFAULT 0,
                criado_em TEXT NOT NULL
            );
            """
        )

        _migrar_v2(conn)
        # corretora de cada negócio: day trade só se casa dentro da mesma corretora (Lei 9.959/2000, art. 8º)
        _garantir_coluna(conn, "movimentacoes", "instituicao", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "movimentacoes", "custos", "REAL DEFAULT 0")   # custos da nota: corretagem, emolumentos, liquidação
        # compra ou venda de ação que veio do exercício de uma opção: o código da opção (o prêmio entra no custo ou na venda)
        _garantir_coluna(conn, "movimentacoes", "opcao", "TEXT DEFAULT ''")
        conn.execute(SQL_OPCOES_NEGOCIOS)
        # proventos como caíram na conta, pelo extrato de Movimentação da B3: a referência da declaração
        conn.execute("""CREATE TABLE IF NOT EXISTS proventos_extrato (
                            ticker TEXT NOT NULL, data TEXT NOT NULL, tipo TEXT NOT NULL, quantidade REAL DEFAULT 0,
                            valor_unitario REAL DEFAULT 0, valor REAL NOT NULL, instituicao TEXT DEFAULT '', importado_em TEXT NOT NULL,
                            PRIMARY KEY (ticker, data, tipo, instituicao, quantidade, valor))""")
        # custo por ação que a empresa atribui às ações bonificadas (vem no aviso aos acionistas; a pessoa informa)
        conn.execute("""CREATE TABLE IF NOT EXISTS custo_bonificacao (
                            ticker TEXT NOT NULL, data TEXT NOT NULL, custo_por_acao REAL NOT NULL,
                            atualizado_em TEXT NOT NULL, PRIMARY KEY (ticker, data))""")
        # foto de destaque e resumo curto da notícia (v3.9): banco antigo ganha as colunas na primeira abertura
        _garantir_coluna(conn, "noticias", "imagem", "TEXT DEFAULT ''")
        _garantir_coluna(conn, "noticias", "resumo", "TEXT DEFAULT ''")
        _indices_upper(conn)

        # A carteira de exemplo entra UMA vez, na criação do banco. Antes entrava toda vez que o app abria com a
        # carteira vazia: quem escolhia "Começar do zero" (ou só tinha o extrato da B3) via os 8 exemplos de volta
        # ao reiniciar. A marca fica no banco; banco que já tem movimentação nunca recebe exemplo.
        if popular_exemplos:
            count = conn.execute("SELECT COUNT(*) FROM ativos").fetchone()[0]
            ja_semeado = conn.execute("SELECT 1 FROM config WHERE chave = 'exemplos_semeados'").fetchone()
            em_uso = conn.execute("SELECT COUNT(*) FROM movimentacoes").fetchone()[0] > 0
            conn.execute("INSERT OR IGNORE INTO config (chave, valor) VALUES ('exemplos_semeados', '1')")
            if count == 0 and not ja_semeado and not em_uso:
                now = agora_iso()
                exemplos = [
                    ("PETR4", "Petrobras PN", "acao_br", "Petróleo e Gás", 100, 36.50, "", 0.0, 1, now, "2025-06-02", ""),
                    ("VALE3", "Vale ON", "acao_br", "Mineração e Exportação", 80, 58.00, "", 0.0, 1, now, "2025-06-02", ""),
                    ("ITUB4", "Itaú Unibanco PN", "acao_br", "Bancos", 120, 34.00, "", 0.0, 1, now, "2025-06-02", ""),
                    ("WEGE3", "WEG ON", "acao_br", "Indústria e Exportação", 60, 44.00, "", 0.0, 1, now, "2025-06-02", ""),
                    ("VGIA11", "Valora CRA Fiagro", "fii", "Fiagro / Crédito", 300, 8.20, "", 0.0, 1, now, "2025-06-02", ""),
                    ("IVVB11", "S&P 500 BRL (ETF)", "etf", "Exterior / Dólar", 15, 340.00, "", 0.0, 1, now, "2025-06-02", ""),
                    ("TESOURO-SELIC", "Tesouro Selic 2029", "renda_fixa", "Renda Fixa Pós", 1, 15000.00, "SELIC", 0.10, 1, now, "2025-06-02", "2029-03-01"),
                    ("TESOURO-IPCA", "Tesouro IPCA+ 2035", "renda_fixa", "Renda Fixa Inflação", 1, 8000.00, "IPCA", 6.50, 1, now, "2025-06-02", "2035-05-15"),
                ]
                conn.executemany(
                    """
                    INSERT INTO ativos (
                        ticker, nome, classe, setor, quantidade, preco_medio, indexador, taxa_anual,
                        exemplo, criado_em, data_aplicacao, data_vencimento
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    exemplos,
                )
    try:   # ETF ganhou classe própria: o que entrou como Ação ou "Exterior / ETFs" passa para ETFs, uma vez por banco
        from classes_carteira import reclassificar_etfs
        reclassificar_etfs(db_path)
    except Exception:
        pass


def get_config(chave: str, default: str = "", db_path: str | None = None) -> str:
    with conectar(db_path) as conn:
        row = conn.execute("SELECT valor FROM config WHERE chave = ?", (chave,)).fetchone()
        return row["valor"] if row else default


def set_config(chave: str, valor: str, db_path: str | None = None) -> None:
    with conectar(db_path) as conn:
        conn.execute(
            "INSERT INTO config (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
            (chave, valor),
        )


def listar_configs_publicas(db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT chave, valor FROM config").fetchall()
    data = {r["chave"]: r["valor"] for r in rows}
    return {
        "brapi_token_configurado": bool(data.get("brapi_token")),
        "ai_provider": data.get("ai_provider", ""),
        "ai_model": data.get("ai_model", ""),
        "ai_base_url": data.get("ai_base_url", "http://localhost:11434/v1"),
        "ai_key_configurada": bool(data.get("ai_api_key")) or data.get("ai_key_onde") == "cofre",
        "ai_key_onde": data.get("ai_key_onde", "") or ("banco" if data.get("ai_api_key") else ""),
    }
