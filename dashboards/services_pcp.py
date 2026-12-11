from typing import Literal
from analysis.models import PEDIDOS_ITENS, PRODUTOS
from home.models import Produtos
from .services_producao import get_relatorios_producao
from django.db.models import F
from utils.data_hora_atual import data_x_dias
from utils.oracle.conectar import executar_oracle
import pandas as pd
import numpy as np


class DashBoardPcp():
    """Gera dashboard de PCP."""

    def __init__(self, chave_familia_produto, local, chave_grupo_produto=None) -> None:
        data_limite_futuro = data_x_dias(4, False)

        pedidos_estoque_negativo = PEDIDOS_ITENS.objects.values(
            'DATA_ENTREGA', 'QUANTIDADE', PEDIDO=F('CHAVE_PEDIDO__NUMPED'), PRODUTO=F('CHAVE_PRODUTO__CODIGO'),
            ESTOQUE_DISPONIVEL=F('CHAVE_PRODUTO__ESTOQUE_DISPONIVEL'), ESTOQUE_ATUAL=F('CHAVE_PRODUTO__ESTOQUE_ATUAL'),
        ).filter(
            CHAVE_PRODUTO__ESTOQUE_DISPONIVEL__lt=0, CHAVE_PRODUTO__CHAVE_FAMILIA=7766,
            QUANTIDADE__gt=F('CHAVE_PRODUTO__ESTOQUE_ATUAL'), DATA_ENTREGA__lte=data_limite_futuro,
        ).exclude(CHAVE_PEDIDO__STATUS='LIQUIDADO').order_by('DATA_ENTREGA')
        dt_pedidos_estoque_negativo = pd.DataFrame(pedidos_estoque_negativo)

        injetado_aberto = get_relatorios_producao(status_ordem_producao_em_aberto=True,
                                                  coluna_producao_liquida=True, coluna_produto=True,
                                                  familia_produto=7766, setor=3)
        dt_injetado_aberto = pd.DataFrame(injetado_aberto)
        dt_injetado_aberto = dt_injetado_aberto.drop(columns=['HORAS_APONTADAS'])
        dt_injetado_aberto = dt_injetado_aberto.rename(columns={'PRODUCAO_LIQUIDA': 'INJETADO'})

        embalado_aberto = get_relatorios_producao(status_ordem_producao_em_aberto=True,
                                                  coluna_producao_liquida=True, coluna_produto=True,
                                                  familia_produto=7766, setor=12)
        dt_embalado_aberto = pd.DataFrame(embalado_aberto)
        dt_embalado_aberto = dt_embalado_aberto.drop(columns=['HORAS_APONTADAS'])
        dt_embalado_aberto = dt_embalado_aberto.rename(columns={'PRODUCAO_LIQUIDA': 'EMBALADO'})

        # TODO: trocar a embalar quando implementar novo sistema de embalagem?
        dt_a_embalar = pd.merge(dt_injetado_aberto, dt_embalado_aberto, 'left', 'PRODUTO').fillna(0)
        dt_a_embalar['A_EMBALAR'] = dt_a_embalar['INJETADO'] - dt_a_embalar['EMBALADO']

        self.demanda = demanda_produtos(chave_familia_produto, local, chave_grupo_produto=chave_grupo_produto)

        if not dt_pedidos_estoque_negativo.empty:
            dt_pedidos_estoque_negativo = pd.merge(dt_pedidos_estoque_negativo, dt_a_embalar,
                                                   'left', 'PRODUTO').fillna(0)
            self.pedidos_estoque_negativo = dt_pedidos_estoque_negativo.to_dict(orient='records')


# TODO: get_relatorio_xxx ou filter django
# TODO: levar em consideração ordens de compra com saldo de entrega em aberto na demanda de embalagem (semi acabado tbm? incluir eletroduto, tubo e varao semiacabados) (mostrar datas?)
# TODO: campo para considerar o maior entre a demanda calculada e manual
# TODO: levar em consideração o espaço fisico dos racks e porta pallets?
# TODO: levar em consideração na demanda os orçamentos perdidos por falta (contar os itens excluidos)
def demanda_produtos(chave_familia_produto: int, local: Literal['Em Estoque', 'Em Maquina'] | None, chave_analysis_produto: int | None = None, chave_grupo_produto: int | None = None) -> list | None:
    """Retorna a demanda a ser produzida com prioridades. Produtos de familia para vendas a demanda é calculada pelas
    notas fiscais, produtos de familia que não são de vendas a demanda é calculada pelas entradas.

    Parametros:
    -----------
    :chave_familia_produto [int]: com a chave da familia de produtos a ser filtrada.
    :local [str | None]: com a local a pesquisar produtos 'Em Estoque' ou 'Em Maquina'. None para ignorar o local.
    :chave_analysis_produto [int | None, default None]: com a chave analysis para buscar produto especifico.
    :chave_grupo_produto [int | None, default None]: com a chave analysis para buscar grupo de produto especifico.

    Retorno:
    --------
    :list[dict]: com a demanda de produtos."""
    filtro_op = ''
    filtro_produto = ''
    order_by = """
        ORDER BY STATUS,
            CASE
                WHEN HORAS_UTEIS_PRODUCAO > 0 THEN 0
                ELSE 1
            END,
            CASE
                WHEN DEMANDA_DISPONIVEL < 0 THEN 0
                ELSE 1
            END,
            CASE
                WHEN ESTOQUE_RESERVADO > 0 THEN 0
                ELSE 1
            END,
            P,
            DEMANDA_DISPONIVEL
    """
    if chave_familia_produto == 7766:
        em_maquina = "NOT"
        if local == 'Em Maquina':
            em_maquina = ""
            order_by = """
                ORDER BY DEMANDA_DISPONIVEL DESC,
                    P DESC
            """

        if local:
            filtro_op = """
                AND PRODUTOS.CPROD {em_maquina} IN (
                    SELECT DISTINCT CHAVE_PRODUTO
                    FROM COPLAS.ORDENS
                    WHERE STATUS NOT IN ('FECHADA', 'CANCELADA')
                )
            """.format(em_maquina=em_maquina)

    if chave_analysis_produto:
        filtro_produto = f"AND PRODUTOS.CPROD = {chave_analysis_produto}"

    filtro_grupo_produto = ""
    filtro_grupo_produto_mp = ""
    if chave_grupo_produto:
        filtro_grupo_produto = f"AND PRODUTOS.CHAVE_GRUPO = {chave_grupo_produto}"
        filtro_grupo_produto_mp = f"AND MATERIAIS.CHAVE_GRUPO = {chave_grupo_produto}"

    tabela_med = """
        SELECT PRODUTOS.CODIGO,
            PRODUTOS.CPROD,
            EXTRACT(MONTH FROM NOTAS.DATA_EMISSAO) || '-' || EXTRACT(YEAR FROM NOTAS.DATA_EMISSAO) AS MES_ANO,
            SUM(NOTAS_ITENS.QUANTIDADE) AS QUANTIDADE,
            UNIDADES.UNIDADE
        FROM COPLAS.UNIDADES,
            COPLAS.CLIENTES,
            COPLAS.NOTAS,
            COPLAS.NOTAS_ITENS,
            COPLAS.PRODUTOS
        WHERE UNIDADES.CHAVE = PRODUTOS.CHAVE_UNIDADE
            AND CLIENTES.CODCLI = NOTAS.CHAVE_CLIENTE
            AND NOTAS.CHAVE = NOTAS_ITENS.CHAVE_NOTA
            AND NOTAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
            AND NOTAS.VALOR_COMERCIAL = 'SIM'
            AND NOTAS.ESPECIE = 'S'
            AND PRODUTOS.CHAVE_FAMILIA = :chave_familia_produto
            {filtro_grupo_produto}
            AND PRODUTOS.FORA_DE_LINHA = 'NAO'
            AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
            AND PRODUTOS.CODIGO NOT LIKE 'KIT %'
            AND PRODUTOS.CODIGO NOT LIKE 'AMOSTRA%'
            AND PRODUTOS.CODIGO NOT LIKE 'CHAVEIRO%'
            AND PRODUTOS.CODIGO NOT LIKE 'MA500-35  - _M%'
            AND PRODUTOS.CODIGO NOT LIKE 'MA500-35  - _,_%'
            AND PRODUTOS.CODIGO NOT LIKE 'TRY-OUT'
            AND PRODUTOS.CHAVE_GRUPO NOT IN (10819, 12217)
            {filtro_produto}
            {filtro_op}
            AND NOTAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
            AND NOTAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
        GROUP BY PRODUTOS.CODIGO,
            PRODUTOS.CPROD,
            EXTRACT(MONTH FROM NOTAS.DATA_EMISSAO) || '-' || EXTRACT(YEAR FROM NOTAS.DATA_EMISSAO),
            UNIDADES.UNIDADE
    """
    tabela_med_mp = """
        SELECT EXTRACT(MONTH FROM NOTAS.DATA_EMISSAO) || '-' || EXTRACT(YEAR FROM NOTAS.DATA_EMISSAO) AS MES_ANO,
            PRODUTOS.CPROD,
            PRODUTOS.CODIGO,
            SUM(NOTAS_ITENS.QUANTIDADE) AS QUANTIDADE
        FROM (
                SELECT DISTINCT PRODUTOS.CPROD,
                    MATERIAIS.CODIGO,
                    PROCESSOS_MATERIAIS.QUANTIDADE
                FROM COPLAS.PROCESSOS,
                    COPLAS.PROCESSOS_MATERIAIS,
                    COPLAS.PRODUTOS,
                    COPLAS.PRODUTOS MATERIAIS
                WHERE PROCESSOS.CHAVE = PROCESSOS_MATERIAIS.CHAVE_PROCESSO
                    AND PROCESSOS.CHAVE_PRODUTO = PRODUTOS.CPROD
                    AND PROCESSOS_MATERIAIS.CHAVE_MATERIAL = MATERIAIS.CPROD
                    AND PROCESSOS.PADRAO = 'SIM'
                    AND PROCESSOS.FORA_LINHA = 'NAO'
                    AND PRODUTOS.FORA_DE_LINHA = 'NAO'
                    AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
                    AND MATERIAIS.FORA_DE_LINHA = 'NAO'
                    AND MATERIAIS.DESENVOLVIMENTO = 'NAO'
                    AND MATERIAIS.CHAVE_FAMILIA = :chave_familia_produto
                    {filtro_grupo_produto_mp}
                    AND PRODUTOS.CODIGO NOT LIKE '%AMOSTRA%'
                    AND PRODUTOS.CODIGO NOT LIKE 'ZKIT%'
                    AND PRODUTOS.CODIGO NOT LIKE 'KIT%'
            ) PRODUTOS,
            COPLAS.NOTAS,
            COPLAS.NOTAS_ITENS
        WHERE NOTAS.CHAVE = NOTAS_ITENS.CHAVE_NOTA
            AND NOTAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
            AND NOTAS.VALOR_COMERCIAL = 'SIM'
            AND NOTAS.ESPECIE = 'S'
            AND NOTAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
            AND NOTAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
        GROUP BY PRODUTOS.CPROD,
            PRODUTOS.CODIGO,
            EXTRACT(MONTH FROM NOTAS.DATA_EMISSAO) || '-' || EXTRACT(YEAR FROM NOTAS.DATA_EMISSAO)
    """

    # Familias que a mediana é pela entrada e não faturamento
    if chave_familia_produto == 7823:
        tabela_med = """
            SELECT PRODUTOS.CODIGO,
                PRODUTOS.CPROD,
                EXTRACT(
                    MONTH
                    FROM ENTRADAS.DATA_EMISSAO
                ) || '-' || EXTRACT(
                    YEAR
                    FROM ENTRADAS.DATA_EMISSAO
                ) AS MES_ANO,
                SUM(ENTRADAS_ITENS.QUANTIDADE) AS QUANTIDADE,
                UNIDADES.UNIDADE
            FROM COPLAS.UNIDADES,
                COPLAS.ENTRADAS,
                COPLAS.ENTRADAS_ITENS,
                COPLAS.PRODUTOS
            WHERE UNIDADES.CHAVE = PRODUTOS.CHAVE_UNIDADE
                AND ENTRADAS.CHAVE = ENTRADAS_ITENS.CHAVE_ENTRADA
                AND ENTRADAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
                AND PRODUTOS.CHAVE_FAMILIA = :chave_familia_produto
                {filtro_grupo_produto}
                AND PRODUTOS.FORA_DE_LINHA = 'NAO'
                AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
                {filtro_produto}
                {filtro_op}
                AND ENTRADAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
                AND ENTRADAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
            GROUP BY PRODUTOS.CODIGO,
                PRODUTOS.CPROD,
                EXTRACT(
                    MONTH
                    FROM ENTRADAS.DATA_EMISSAO
                ) || '-' || EXTRACT(
                    YEAR
                    FROM ENTRADAS.DATA_EMISSAO
                ),
                UNIDADES.UNIDADE
        """
        tabela_med_mp = """
            SELECT EXTRACT(
                    MONTH
                    FROM ENTRADAS.DATA_EMISSAO
                ) || '-' || EXTRACT(
                    YEAR
                    FROM ENTRADAS.DATA_EMISSAO
                ) AS MES_ANO,
                PRODUTOS.CPROD,
                PRODUTOS.CODIGO,
                SUM(ENTRADAS_ITENS.QUANTIDADE) AS QUANTIDADE
            FROM (
                    SELECT DISTINCT PRODUTOS.CPROD,
                        MATERIAIS.CODIGO,
                        PROCESSOS_MATERIAIS.QUANTIDADE
                    FROM COPLAS.PROCESSOS,
                        COPLAS.PROCESSOS_MATERIAIS,
                        COPLAS.PRODUTOS,
                        COPLAS.PRODUTOS MATERIAIS
                    WHERE PROCESSOS.CHAVE = PROCESSOS_MATERIAIS.CHAVE_PROCESSO
                        AND PROCESSOS.CHAVE_PRODUTO = PRODUTOS.CPROD
                        AND PROCESSOS_MATERIAIS.CHAVE_MATERIAL = MATERIAIS.CPROD
                        AND PROCESSOS.PADRAO = 'SIM'
                        AND PROCESSOS.FORA_LINHA = 'NAO'
                        AND PRODUTOS.FORA_DE_LINHA = 'NAO'
                        AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
                        AND MATERIAIS.FORA_DE_LINHA = 'NAO'
                        AND MATERIAIS.DESENVOLVIMENTO = 'NAO'
                        AND MATERIAIS.CHAVE_FAMILIA = :chave_familia_produto
                        {filtro_grupo_produto_mp}
                ) PRODUTOS,
                COPLAS.ENTRADAS,
                COPLAS.ENTRADAS_ITENS
            WHERE ENTRADAS.CHAVE = ENTRADAS_ITENS.CHAVE_ENTRADA
                AND ENTRADAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
                AND ENTRADAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
                AND ENTRADAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
            GROUP BY PRODUTOS.CPROD,
                PRODUTOS.CODIGO,
                EXTRACT(
                    MONTH
                    FROM ENTRADAS.DATA_EMISSAO
                ) || '-' || EXTRACT(
                    YEAR
                    FROM ENTRADAS.DATA_EMISSAO
                )
        """

    tabela_med = tabela_med.format(filtro_produto=filtro_produto, filtro_op=filtro_op,
                                   filtro_grupo_produto=filtro_grupo_produto)
    tabela_med_mp = tabela_med_mp.format(filtro_grupo_produto_mp=filtro_grupo_produto_mp)

    sql = """
        SELECT DISTINCT CASE
                WHEN ABC = 'A' THEN 1
                WHEN ABC = 'B' THEN 2
                WHEN ABC = 'C'
                AND IND LIKE 'IND%' THEN 3
                ELSE 4
            END AS P,
            ABC,
            IND,
            CODIGO,
            CPROD,
            UNIDADE,
            PESO_LIQUIDO,
            QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) AS QUANTIDADE_MEDIANA,
            ESTOQUE_ATUAL,
            ESTOQUE_DISPONIVEL,
            ESTOQUE_RESERVADO,
            COALESCE(PP_MP_PROCESSO, 0) AS PP_MP_PROCESSO,
            PROXIMA_ENTREGA,
            ULTIMA_ENTREGA,
            CASE
                WHEN QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) = 0 THEN CASE
                    WHEN ESTOQUE_DISPONIVEL < 0 THEN 0
                    ELSE 1
                END
                ELSE (
                    ESTOQUE_DISPONIVEL
                ) / (QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0))
            END * 100 AS DEMANDA_DISPONIVEL,
            CASE
                WHEN QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) < ESTOQUE_DISPONIVEL THEN 0
                ELSE QUANTIDADE_MEDIANA_SEM_0 - ESTOQUE_DISPONIVEL + COALESCE(PP_MP_PROCESSO, 0)
            END A_PRODUZIR,
            COALESCE(HORAS_PRODUCAO, 0) AS HORAS_PRODUCAO,
            CASE
                WHEN QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) < ESTOQUE_DISPONIVEL THEN 0
                ELSE QUANTIDADE_MEDIANA_SEM_0 - ESTOQUE_DISPONIVEL + COALESCE(PP_MP_PROCESSO, 0)
            END * COALESCE(HORAS_PRODUCAO, 0) AS HORAS_UTEIS_PRODUCAO,
            NUMERO_MODULOS,
            CASE
                WHEN ESTOQUE_DISPONIVEL < 0 THEN '0 NEGATIVO URGENTE ENTRAR EM MAQUINA'
                WHEN CASE
                    WHEN QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) = 0 THEN CASE
                        WHEN ESTOQUE_DISPONIVEL < 0 THEN 0
                        ELSE 1
                    END
                    ELSE (
                        ESTOQUE_DISPONIVEL
                    ) / (QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0))
                END * 100 <= 10 THEN '1 URGENTE ENTRAR EM MAQUINA'
                WHEN CASE
                    WHEN QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0) = 0 THEN CASE
                        WHEN ESTOQUE_DISPONIVEL < 0 THEN 0
                        ELSE 1
                    END
                    ELSE (
                        ESTOQUE_DISPONIVEL
                    ) / (QUANTIDADE_MEDIANA_SEM_0 + COALESCE(PP_MP_PROCESSO, 0))
                END * 100 < 50 THEN '2 ENTRAR EM MAQUINA'
            END AS STATUS
        FROM (
                SELECT PERIODO.ABC,
                    PERIODO.IND,
                    PERIODO.CODIGO,
                    PERIODO.CPROD,
                    PERIODO.PESO_LIQUIDO,
                    PERIODO.ESTOQUE_ATUAL,
                    PERIODO.ESTOQUE_DISPONIVEL,
                    PERIODO.ESTOQUE_RESERVADO,
                    PERIODO.UNIDADE,
                    CASE
                        WHEN (
                            PERIODO.ABC = 'C'
                            AND SUM(
                                CASE
                                    WHEN MED.QUANTIDADE IS NULL
                                    OR MED.QUANTIDADE = 0 THEN 1
                                    ELSE 0
                                END
                            ) >= 5
                        )
                        OR PERIODO.ESTRATEGICO = 'ESTRATEGICO' THEN 0
                        ELSE MEDIAN(MED.QUANTIDADE)
                    END AS QUANTIDADE_MEDIANA_SEM_0,
                    PERIODO.PROXIMA_ENTREGA,
                    PERIODO.ULTIMA_ENTREGA,
                    PERIODO.HORAS_PRODUCAO,
                    PERIODO.NUMERO_MODULOS
                FROM (
                        SELECT CASE
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE A%' THEN 'A'
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE B%' THEN 'B'
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE C%' THEN 'C'
                                ELSE 'C'
                            END AS ABC,
                            CASE
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%INDUSTRIA A%' THEN 'IND A'
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%INDUSTRIA B%' THEN 'IND B'
                            END AS IND,
                            CASE
                                WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTRATEGICO%' THEN 'ESTRATEGICO'
                            END AS ESTRATEGICO,
                            PRODUTOS.CODIGO,
                            PRODUTOS.CPROD,
                            PRODUTOS.PESO_LIQUIDO,
                            PRODUTOS.ESTOQUE_ATUAL,
                            PRODUTOS.ESTOQUE_DISPONIVEL,
                            PRODUTOS.ESTOQUE_RESERVADO,
                            PERIODO.MES_ANO,
                            UNIDADES.UNIDADE,
                            PEDIDOS.PROXIMA_ENTREGA,
                            PEDIDOS.ULTIMA_ENTREGA,
                            HORAS_PRODUCAO.HORAS_PRODUCAO,
                            HORAS_PRODUCAO.NUMERO_MODULOS
                        FROM (
                                SELECT PROCESSOS.CHAVE_PRODUTO,
                                    PROCESSOS_OPERACOES.TEMPO_TOTAL / 60 / 60 AS HORAS_PRODUCAO,
                                    MOLDES.NUMERO_MODULOS
                                FROM COPLAS.PROCESSOS,
                                    COPLAS.PROCESSOS_OPERACOES,
                                    COPLAS.MOLDES
                                WHERE PROCESSOS.CHAVE = PROCESSOS_OPERACOES.CHAVE_PROCESSO
                                    AND PROCESSOS_OPERACOES.CHAVE_MOLDE = MOLDES.CHAVE(+)
                                    AND PROCESSOS_OPERACOES.CHAVE_SETOR = 3
                                    AND PROCESSOS.PADRAO = 'SIM'
                            ) HORAS_PRODUCAO,
                            (
                                SELECT PEDIDOS_ITENS.CHAVE_PRODUTO,
                                    MIN(PEDIDOS_ITENS.DATA_ENTREGA) AS PROXIMA_ENTREGA,
                                    MAX(PEDIDOS_ITENS.DATA_ENTREGA) AS ULTIMA_ENTREGA
                                FROM COPLAS.PEDIDOS,
                                    COPLAS.PEDIDOS_ITENS
                                WHERE PEDIDOS.CHAVE = PEDIDOS_ITENS.CHAVE_PEDIDO
                                    AND EXISTS(
                                        SELECT CHAVE
                                        FROM COPLAS.PEDIDOS_TIPOS
                                        WHERE VALOR_COMERCIAL = 'SIM'
                                            AND CHAVE = PEDIDOS.CHAVE_TIPO
                                    )
                                    AND PEDIDOS.STATUS != 'LIQUIDADO'
                                GROUP BY PEDIDOS_ITENS.CHAVE_PRODUTO
                            ) PEDIDOS,
                            COPLAS.UNIDADES,
                            COPLAS.PRODUTOS,
                            (
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-12' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-12' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-11' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-11' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-10' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-10' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-9' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-9' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-8' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-8' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-7' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-7' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-6' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-6' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-5' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-5' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-4' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-4' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-3' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-3' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-2' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-2' MONTH) AS MES_ANO FROM DUAL UNION ALL
                                SELECT EXTRACT(MONTH FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-1' MONTH) || '-' || EXTRACT(YEAR FROM TRUNC(SYSDATE, 'MM') + INTERVAL '-1' MONTH) AS MES_ANO FROM DUAL
                            ) PERIODO
                        WHERE PRODUTOS.CPROD = HORAS_PRODUCAO.CHAVE_PRODUTO(+)
                            AND PRODUTOS.CPROD = PEDIDOS.CHAVE_PRODUTO(+)
                            AND PRODUTOS.CHAVE_UNIDADE = UNIDADES.CHAVE
                            AND PRODUTOS.CHAVE_FAMILIA = :chave_familia_produto
                            {filtro_grupo_produto}
                            AND PRODUTOS.FORA_DE_LINHA = 'NAO'
                            AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
                            AND PRODUTOS.CODIGO NOT LIKE 'KIT %'
                            AND PRODUTOS.CODIGO NOT LIKE 'AMOSTRA%'
                            AND PRODUTOS.CODIGO NOT LIKE 'CHAVEIRO%'
                            AND PRODUTOS.CODIGO NOT LIKE 'MA500-35  - _M%'
                            AND PRODUTOS.CODIGO NOT LIKE 'MA500-35  - _,_%'
                            AND PRODUTOS.CODIGO NOT LIKE 'TRY-OUT'
                            AND PRODUTOS.CHAVE_GRUPO NOT IN (10819, 12217)
                            {filtro_produto}
                            {filtro_op}
                    ) PERIODO,
                    (
                        {tabela_med}
                    ) MED
                WHERE PERIODO.CODIGO = MED.CODIGO(+)
                    AND PERIODO.MES_ANO = MED.MES_ANO(+)
                GROUP BY PERIODO.ABC,
                    PERIODO.IND,
                    PERIODO.ESTRATEGICO,
                    PERIODO.CODIGO,
                    PERIODO.CPROD,
                    PERIODO.PESO_LIQUIDO,
                    PERIODO.ESTOQUE_ATUAL,
                    PERIODO.ESTOQUE_DISPONIVEL,
                    PERIODO.ESTOQUE_RESERVADO,
                    PERIODO.UNIDADE,
                    PERIODO.PROXIMA_ENTREGA,
                    PERIODO.ULTIMA_ENTREGA,
                    PERIODO.HORAS_PRODUCAO,
                    PERIODO.NUMERO_MODULOS
            ) PROD,
            (
                SELECT CODIGO AS PP_MP_CODIGO,
                    SUM(CASE
                        WHEN QUANTIDADE_MEDIANA_SEM_0 IS NULL
                        OR QUANTIDADE_MEDIANA_SEM_0 < ESTOQUE_DISPONIVEL THEN 0
                        ELSE QUANTIDADE_MEDIANA_SEM_0 - ESTOQUE_DISPONIVEL
                    END * QUANTIDADE_PROCESSO) PP_MP_PROCESSO
                FROM (
                        SELECT PERIODO.CODIGO,
                            CASE
                                WHEN (
                                    PERIODO.ABC = 'C'
                                    AND SUM(
                                        CASE
                                            WHEN MED.QUANTIDADE IS NULL
                                            OR MED.QUANTIDADE = 0 THEN 1
                                            ELSE 0
                                        END
                                    ) >= 4
                                )
                                OR PERIODO.ESTRATEGICO = 'ESTRATEGICO' THEN 0
                                ELSE MEDIAN(MED.QUANTIDADE)
                            END AS QUANTIDADE_MEDIANA_SEM_0,
                            PERIODO.ESTOQUE_DISPONIVEL,
                            PERIODO.QUANTIDADE_PROCESSO
                        FROM (
                                SELECT PRODUTOS.CPROD,
                                    PRODUTOS.CODIGO,
                                    CASE
                                        WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE A%' THEN 'A'
                                        WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE B%' THEN 'B'
                                        WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTOQUE C%' THEN 'C'
                                        ELSE 'C'
                                    END AS ABC,
                                    CASE
                                        WHEN PRODUTOS.CARACTERISTICA2 LIKE '%ESTRATEGICO%' THEN 'ESTRATEGICO'
                                    END AS ESTRATEGICO,
                                    PRODUTOS.ESTOQUE_DISPONIVEL,
                                    PRODUTOS.QUANTIDADE AS QUANTIDADE_PROCESSO
                                FROM (
                                        SELECT DISTINCT PRODUTOS.CPROD,
                                            MATERIAIS.CODIGO,
                                            PRODUTOS.CARACTERISTICA2,
                                            PRODUTOS.ESTOQUE_DISPONIVEL,
                                            PROCESSOS_MATERIAIS.QUANTIDADE
                                        FROM COPLAS.PROCESSOS,
                                            COPLAS.PROCESSOS_MATERIAIS,
                                            COPLAS.PRODUTOS,
                                            COPLAS.PRODUTOS MATERIAIS
                                        WHERE PROCESSOS.CHAVE = PROCESSOS_MATERIAIS.CHAVE_PROCESSO
                                            AND PROCESSOS.CHAVE_PRODUTO = PRODUTOS.CPROD
                                            AND PROCESSOS_MATERIAIS.CHAVE_MATERIAL = MATERIAIS.CPROD
                                            AND PROCESSOS.PADRAO = 'SIM'
                                            AND PROCESSOS.FORA_LINHA = 'NAO'
                                            AND PRODUTOS.FORA_DE_LINHA = 'NAO'
                                            AND PRODUTOS.DESENVOLVIMENTO = 'NAO'
                                            AND MATERIAIS.FORA_DE_LINHA = 'NAO'
                                            AND MATERIAIS.DESENVOLVIMENTO = 'NAO'
                                            AND MATERIAIS.CHAVE_FAMILIA = :chave_familia_produto
                                            {filtro_grupo_produto_mp}
                                            AND PRODUTOS.CODIGO NOT LIKE '%AMOSTRA%'
                                            AND PRODUTOS.CODIGO NOT LIKE 'ZKIT%'
                                            AND PRODUTOS.CODIGO NOT LIKE 'KIT%'
                                    ) PRODUTOS
                            ) PERIODO,
                            (
                                {tabela_med_mp}
                            ) MED
                        WHERE PERIODO.CODIGO = MED.CODIGO(+)
                            AND PERIODO.CPROD = MED.CPROD(+)
                        GROUP BY PERIODO.CPROD,
                            PERIODO.ABC,
                            PERIODO.ESTRATEGICO,
                            PERIODO.CODIGO,
                            PERIODO.ESTOQUE_DISPONIVEL,
                            PERIODO.QUANTIDADE_PROCESSO
                    )
                GROUP BY CODIGO
            ) PP_MP_PROCESSO
        WHERE CODIGO = PP_MP_CODIGO(+)
        {order_by}
    """

    sql = sql.format(filtro_op=filtro_op, order_by=order_by, filtro_produto=filtro_produto,
                     tabela_med=tabela_med, tabela_med_mp=tabela_med_mp, filtro_grupo_produto=filtro_grupo_produto,
                     filtro_grupo_produto_mp=filtro_grupo_produto_mp)

    resultado = executar_oracle(sql, exportar_cabecalho=True, chave_familia_produto=chave_familia_produto)

    if not resultado:
        return []

    # Calculo de demanda quando definido maxima
    dt_demanda_padrao = pd.DataFrame(resultado)

    produtos = Produtos.objects.values(
        CPROD=F('chave_analysis'), ESTOQUE_MAXIMO=F('estoque_maximo'),
        ESTOQUE_BAIXO_PERCENTUAL=F('estoque_baixo_percentual'),
        ESTOQUE_CRITICO_PERCENTUAL=F('estoque_critico_percentual')
    )
    if chave_analysis_produto:
        produtos = produtos.filter(chave_analysis=chave_analysis_produto)
        if not produtos:
            produtos = [{'CPROD': 0, 'ESTOQUE_MAXIMO': 0,
                         'ESTOQUE_BAIXO_PERCENTUAL': 0, 'ESTOQUE_CRITICO_PERCENTUAL': 0}]
    dt_produtos = pd.DataFrame(produtos).apply(pd.to_numeric)

    dt_demanda = pd.merge(dt_demanda_padrao, dt_produtos, 'left', 'CPROD')

    # fillna troca o que está como None, substituir nan por 0 por coluna
    dt_demanda.loc[dt_demanda['ESTOQUE_MAXIMO'] != dt_demanda['ESTOQUE_MAXIMO'], 'ESTOQUE_MAXIMO'] = 0
    dt_demanda.loc[dt_demanda['ESTOQUE_BAIXO_PERCENTUAL'] !=
                   dt_demanda['ESTOQUE_BAIXO_PERCENTUAL'], 'ESTOQUE_BAIXO_PERCENTUAL'] = 0
    dt_demanda.loc[dt_demanda['ESTOQUE_CRITICO_PERCENTUAL'] !=
                   dt_demanda['ESTOQUE_CRITICO_PERCENTUAL'], 'ESTOQUE_CRITICO_PERCENTUAL'] = 0

    demanda_considerar = np.where(dt_demanda['ESTOQUE_MAXIMO'] > 0, dt_demanda['ESTOQUE_MAXIMO'],
                                  dt_demanda['QUANTIDADE_MEDIANA'])
    estoque_baixo_considerar = np.where(dt_demanda['ESTOQUE_BAIXO_PERCENTUAL'] > 0,
                                        dt_demanda['ESTOQUE_BAIXO_PERCENTUAL'], 50)
    estoque_critico_considerar = np.where(dt_demanda['ESTOQUE_CRITICO_PERCENTUAL'] > 0,
                                          dt_demanda['ESTOQUE_CRITICO_PERCENTUAL'], 10)

    dt_demanda['DEMANDA_MAXIMA_DISPONIVEL'] = np.select(
        condlist=[(demanda_considerar == 0) & (dt_demanda['ESTOQUE_DISPONIVEL'] < 0),
                  (demanda_considerar == 0) & (dt_demanda['ESTOQUE_DISPONIVEL'] >= 0)],
        choicelist=[0, 100],
        default=dt_demanda['ESTOQUE_DISPONIVEL'] / demanda_considerar * 100
    )
    dt_demanda['A_PRODUZIR_MAXIMO'] = np.where(dt_demanda['ESTOQUE_DISPONIVEL'] > demanda_considerar, 0,
                                               demanda_considerar - dt_demanda['ESTOQUE_DISPONIVEL'])
    dt_demanda['HORAS_UTEIS_PRODUCAO_MAXIMA'] = dt_demanda['A_PRODUZIR_MAXIMO'] * dt_demanda['HORAS_PRODUCAO']
    dt_demanda['STATUS_MAXIMO'] = np.select(
        condlist=[dt_demanda['ESTOQUE_DISPONIVEL'] < 0,
                  dt_demanda['DEMANDA_MAXIMA_DISPONIVEL'] <= estoque_critico_considerar,
                  dt_demanda['DEMANDA_MAXIMA_DISPONIVEL'] < estoque_baixo_considerar,],
        choicelist=['0 NEGATIVO URGENTE ENTRAR EM MAQUINA', '1 URGENTE ENTRAR EM MAQUINA', '2 ENTRAR EM MAQUINA',],
        default=None  # type:ignore
    )

    # Reordenar
    dt_demanda['HORAS_UTEIS_ORDEM'] = np.where(dt_demanda['HORAS_UTEIS_PRODUCAO_MAXIMA'] > 0, 0, 1)
    dt_demanda['DEMANDA_DISPONIVEL_ORDEM'] = np.where(dt_demanda['DEMANDA_MAXIMA_DISPONIVEL'] < 0, 0, 1)
    dt_demanda['ESTOQUE_RESERVADO_ORDEM'] = np.where(dt_demanda['ESTOQUE_RESERVADO'] > 0, 0, 1)
    dt_demanda = dt_demanda.sort_values(['STATUS_MAXIMO', 'HORAS_UTEIS_ORDEM', 'DEMANDA_DISPONIVEL_ORDEM',
                                         'ESTOQUE_RESERVADO_ORDEM', 'P', 'DEMANDA_MAXIMA_DISPONIVEL',])
    if chave_familia_produto == 7766:
        if local == 'Em Maquina':
            dt_demanda = dt_demanda.sort_values(['DEMANDA_MAXIMA_DISPONIVEL', 'P',], ascending=[False, False])

    resultado = dt_demanda.to_dict(orient='records')

    return resultado


# TODO: get_relatorio_xxx ou filter django
def quantidade_produto_12_meses(produto: PRODUTOS) -> list | None:
    """Retorna a quantidade vendida/entrada do produto nos ultimos 12 meses mes a mes.

    Parametros:
    -----------
    :produto [PRODUTOS]: com o produto analysis.

    Retorno:
    --------
    :list[dict]: com a quantidade vendida/entrada do produto."""
    chave_analysis_produto = produto.CPROD
    sql = """
        SELECT PERIODO.ANO_MES,
            COALESCE(MED.QUANTIDADE, 0) AS QUANTIDADE
        FROM (
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-12' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-11' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-10' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-9' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-8' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-7' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-6' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-5' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-4' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-3' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-2' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-1' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL
            ) PERIODO,
            (
                SELECT PRODUTOS.CODIGO,
                    TO_CHAR(NOTAS.DATA_EMISSAO, 'YYYY-MM') AS ANO_MES,
                    SUM(NOTAS_ITENS.QUANTIDADE) AS QUANTIDADE
                FROM COPLAS.NOTAS,
                    COPLAS.NOTAS_ITENS,
                    COPLAS.PRODUTOS
                WHERE NOTAS.CHAVE = NOTAS_ITENS.CHAVE_NOTA
                    AND NOTAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
                    AND NOTAS.VALOR_COMERCIAL = 'SIM'
                    AND NOTAS.ESPECIE = 'S'
                    AND PRODUTOS.CPROD = :chave_analysis_produto
                    AND NOTAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
                    AND NOTAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
                GROUP BY PRODUTOS.CODIGO,
                    TO_CHAR(NOTAS.DATA_EMISSAO, 'YYYY-MM')
            ) MED
        WHERE PERIODO.ANO_MES = MED.ANO_MES(+)
        ORDER BY PERIODO.ANO_MES
    """

    # Familias que é pela entrada e não faturamento
    if produto.CHAVE_FAMILIA.CHAVE == 7823:  # type:ignore
        sql = """
            SELECT PERIODO.ANO_MES,
                COALESCE(MED.QUANTIDADE, 0) AS QUANTIDADE
            FROM (
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-12' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-11' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-10' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-9' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-8' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-7' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-6' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-5' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-4' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-3' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-2' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL UNION ALL
                    SELECT TO_CHAR(TRUNC(SYSDATE, 'MM') + INTERVAL '-1' MONTH, 'YYYY-MM') AS ANO_MES FROM DUAL
                ) PERIODO,
                (
                    SELECT PRODUTOS.CODIGO,
                        TO_CHAR(ENTRADAS.DATA_EMISSAO, 'YYYY-MM') AS ANO_MES,
                        SUM(ENTRADAS_ITENS.QUANTIDADE) AS QUANTIDADE
                    FROM COPLAS.ENTRADAS,
                        COPLAS.ENTRADAS_ITENS,
                        COPLAS.PRODUTOS
                    WHERE ENTRADAS.CHAVE = ENTRADAS_ITENS.CHAVE_ENTRADA
                        AND ENTRADAS_ITENS.CHAVE_PRODUTO = PRODUTOS.CPROD
                        AND PRODUTOS.CPROD = :chave_analysis_produto
                        AND ENTRADAS.DATA_EMISSAO >= TRUNC(SYSDATE, 'MM') - INTERVAL '12' MONTH
                        AND ENTRADAS.DATA_EMISSAO <= LAST_DAY(TRUNC(SYSDATE, 'MM') - INTERVAL '1' MONTH)
                    GROUP BY PRODUTOS.CODIGO,
                        TO_CHAR(ENTRADAS.DATA_EMISSAO, 'YYYY-MM')
                ) MED
            WHERE PERIODO.ANO_MES = MED.ANO_MES(+)
            ORDER BY PERIODO.ANO_MES
        """

    resultado = executar_oracle(sql, exportar_cabecalho=True, chave_analysis_produto=chave_analysis_produto)

    if not resultado:
        return []

    return resultado
