-- Migration 070: um template por nome e idioma em wapp_templates (W5, decisão D3 de 19/10/2026).
-- Template recriado na Meta com o mesmo nome ganhava linha nova (o upsert era por template_id_meta).
-- Fica uma linha por (nome, idioma): a que tem finalidade; sem finalidade, a sincronizada por último.
-- A sincronização seguinte grava nela o template_id_meta atual da Meta.

DELETE FROM wapp_templates
WHERE id IN (
    SELECT id
    FROM (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY nome, idioma
                   ORDER BY (finalidade IS NOT NULL) DESC, sincronizado_em DESC, id DESC
               ) AS posicao
        FROM wapp_templates
    )
    WHERE posicao > 1
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_wapp_tpl_nome_idioma ON wapp_templates(nome, idioma);
