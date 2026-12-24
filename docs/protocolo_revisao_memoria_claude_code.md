# Metodologia de Revisão Periódica da Memória do Claude Code — QiON

## Onde a memória vive
`%USERPROFILE%\.claude\projects\c--Dev-qion\memory\` (o nome vem da pasta do repositório: os dois
scripts de conferência o montam a partir dela) — confirmado por observação direta nesta
sessão (índice `MEMORY.md` + arquivos de tópico individuais). Fora do repositório `C:\Dev\qion` —
nunca versionada pelo git, nunca sincronizada automaticamente com a memória do Cowork nem com
`OneDrive\Documentação\`.

Formato real dos arquivos: frontmatter YAML (`name`, `description`, `metadata:` com `node_type`,
`type` — `user`/`feedback`/`project`/`reference` —, `originSessionId` e `modified:`, a data da
última revisão em `AAAA-MM-DD`, ver "Como corrigir") seguido de corpo em markdown; memórias do
tipo `feedback`/`project` tendem a ter seções `**Why:**`/`**How to apply:**`. `MEMORY.md` é só o
índice, sem frontmatter. Desde o item 19.109 (05/12/2026) as linhas são agrupadas por tema: cada
linha junta as memórias de um mesmo assunto e cita PR como `#N`. Nas linhas de itens fechados, a
memória aparece só pelo nome curto, sem link; a legenda no topo do índice diz como montar o nome do
arquivo a partir do nome curto. Todo arquivo de memória da pasta continua citado no índice, por
link ou por nome curto.

## Origem inicial (evento único, 2026-08-09)
A baseline desta memória foi estabelecida nesta data a partir da semente estática em
`OneDrive\Documentação\Memória do Projeto\Code\` (7 arquivos), reconciliada com o estado real do
código pela primeira execução deste prompt (Lote 4). O OneDrive **não é lido novamente** em
execuções seguintes — a partir daqui, esta pasta local é a única fonte da verdade da memória do
Claude Code neste projeto.

## Quando revisar
A cada execução de `docs/prompt_governanca_versao.md` (Passo 8.3), quando o script de frescor
(`scripts/check_claude_memory_freshness.py`, Lote 2) sinalizar arquivos além do limiar de idade.
`scripts/check_claude_memory_pendencias.py` (também Passo 8.3) sinaliza candidatos adicionais, por
veracidade de alegação de pendência (commit já mesclado, PR já fechada, arquivo citado que não
existe mais) em vez de idade de arquivo — complementar ao script de frescor, não substituto.
O script de pendências guarda a lista de ocorrências de cada rodada em `.pendencias_estado.json`, na
própria pasta de memória (fora do repositório), e na rodada seguinte mostra as ocorrências novas e as
que sumiram: são essas que a revisão confere primeiro. Sem lista anterior (primeira rodada, ou lista
ilegível), o script só grava a lista. Numa rodada fora da release (investigação, levantamento), use
`--sem-gravar`: o script compara com a lista anterior, mas não a regrava (item 17.39).
Também pode ser executada avulsa, a qualquer momento, sob pedido direto do usuário.

## O que checar em cada arquivo de memória
Para cada arquivo sinalizado (e, na primeira execução, para todos):

1. **Alegações de status** ("implementado", "pendente", "em andamento"): confirmar contra
   `git log`, `CHANGELOG.md` e/ou leitura direta do código — nunca contra a data do arquivo isolada.
2. **Caminhos de arquivo e números de linha citados**: confirmar que ainda existem e apontam para o
   trecho certo (`git grep`/leitura direta); corrigir se o código moveu.
3. **Decisões vinculadas a commits**: confirmar que o commit citado existe e faz o que a memória
   diz (`git show --stat <hash>`).
4. **Duplicação/sobreposição** entre arquivos de memória: mesclar em um único arquivo quando dois
   cobrirem o mesmo tópico; nunca manter duas fontes conflitantes.

## Como corrigir
- **Correção factual objetiva** (caminho errado, status errado, commit certo identificado): corrigir
  diretamente no arquivo de memória, preservando a estrutura original (frontmatter, seções
  "Why"/"How to apply" quando existirem).
- **Registro da revisão:** todo arquivo revisado por ter sido sinalizado pelo script de frescor,
  corrigido ou não, recebe `modified: AAAA-MM-DD` (a data da revisão) no bloco `metadata:` do
  frontmatter: troca-se o valor quando o campo existe, ou cria-se a linha no fim do bloco, com a mesma
  indentação das outras chaves, quando não existe. Nenhuma outra mudança no frontmatter, e o fim de
  linha original do arquivo fica preservado. É esse campo que zera o aviso de idade:
  `scripts/check_claude_memory_freshness.py` usa a data do `modified:` antes do horário do arquivo.
- **Nota de revisão:** todo arquivo corrigido ganha, no fim do corpo, um parágrafo que começa com
  `**Revisão AAAA-MM-DD:**` (a data da revisão) e diz o que foi conferido ou corrigido (por exemplo,
  "PR #N mesclada"). O script de pendências conta as ocorrências com evidência de um arquivo com essa
  nota como já revisadas e mostra à parte as que ainda falta revisar; nota fora desse formato não conta.
  A chave de cada ocorrência é o arquivo, o gatilho e o texto do parágrafo onde ela está, sem o bloco
  `metadata:`; por isso trocar o `modified:` não faz a ocorrência aparecer como nova e sumida. Qualquer
  outra mudança no texto desse parágrafo muda a chave: quando a revisão edita o `description:` ou um
  parágrafo do corpo que tem ocorrência (por exemplo, para tirar dele uma nota de revisão fora do lugar),
  cada ocorrência desse parágrafo aparece uma vez como nova e uma como sumida, no mesmo arquivo e com o
  mesmo gatilho. Esses pares são esperados: quem planeja a revisão já os prevê, e o relatório os explica
  e não os conta como pendência nova.
- **Julgamento de escopo/arquivamento** (se um tópico de memória ainda é relevante, se duas memórias
  devem virar uma): reportar como pendente de decisão no relatório (abaixo), não decidir sozinho.
- Nunca escrever em `OneDrive\Documentação\` nem na memória do Cowork — fora do alcance e do escopo
  desta metodologia.

## Relatório de saída
Toda execução (mesmo sem correções) atualiza `docs/relatorio_revisao_memoria_claude_code.md`
(sobrescrito a cada rodada, rastreado pelo git) com: data, lista de arquivos revisados, o que foi
corrigido em cada um (ou "sem alterações"), quantas ocorrências do script de pendências são novas e
quantas sumiram desde a lista anterior, e a lista de pendências de decisão. Esse relatório é o
único ponto de visibilidade cruzada — nem o Cowork nem o usuário têm acesso direto à pasta de
memória do Claude Code, então o relatório é a fonte da verdade sobre o que essa revisão encontrou.
