# CHANGELOG — QiON

Todas as mudanças notáveis deste projeto são documentadas neste arquivo.  
Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/).  
Versionamento segue [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [1.85.2] — 2026-12-26

### Corrigido

- **Atendimento — operadora com receita ativa**: a operadora do atendimento não pode ser posta, trocada nem retirada enquanto houver receita não cancelada; a tela diz o motivo e o que fazer.
- **Financeiro — baixa do lote de convênio**: a baixa é recusada enquanto houver no lote atendimento que não está concluído, por exemplo um que foi reaberto.
- **Atendimento — quantidade do serviço**: a quantidade vai de 1 a 999, também no total quando o mesmo serviço é incluído de novo; um número muito grande deixa de dar erro no servidor.
- **Financeiro — parcelas**: as parcelas são contadas em centavos e diferem em no máximo R$ 0,01; só é recusado o valor com menos centavos do que parcelas.
- **Valores negativos**: um valor negativo menor que um centavo é recusado, em vez de virar zero.
- **Importação — serviços do atendimento**: quantidade fora de 1 a 999 e valor acima de R$ 999.999.999,99 são recusados na carga, e o valor é gravado em centavos; o manual de exportação e a especificação trazem os limites.

---

## [1.85.1] — 2026-12-23

### Corrigido

- **Financeiro — lote de convênio**: ao gravar o lote, cada atendimento é conferido de novo; se algum deixou de ser um atendimento concluído daquela operadora, o lote inteiro é recusado com o motivo e a tela volta sem ele.
- **Financeiro e atendimento — valores**: lançamento, recebimento, lote, cadastro de serviços e serviço do atendimento recusam valor que não é número ou que passa de R$ 999.999.999,99 e gravam em centavos; o recebimento aceita no máximo 24 parcelas, nenhuma menor que R$ 0,01.
- **Recuperação de senha — tempo de resposta**: a tela responde antes de procurar a conta, e o tempo da resposta não mostra mais se o e-mail tem cadastro.
- **WhatsApp — endereço no consentimento**: o consentimento passa a guardar o endereço de rede de quem o registrou no sistema (não o do paciente). Atrás do nginx, os registros anteriores ficaram com `127.0.0.1`, que não é o endereço verdadeiro e não pode ser recuperado.
- **Documentos — assinatura sem carimbo de tempo**: com `QUION_TSA_URL` vazia, a assinatura sai no nível PAdES B-B, sem buscar os dados de longo prazo, e o log mostra esse nível; com o valor padrão, nada muda.
- **Instalação própria — atualização e partida**: o roteiro confere o segredo de sessão e para antes de trocar o código ou ligar o serviço quando ele é recusado; o README aponta para os dois runbooks de instalação em servidor.
- **Deploy — scripts do Windows**: `enviar-codigo.ps1` e `preparar-nova-maquina.ps1` acham o repositório pela própria posição, sem depender da pasta `C:\Dev\qion`.

### Alterado

- **Dependências — psutil**: sai das dependências do servidor e passa às de desenvolvimento; a instalação da versão não precisa atualizar bibliotecas.

---

## [1.85.0] — 2026-12-21

### Alterado

- **Dependências — pisos de bibliotecas**: os pisos sobem para Pillow 13.0.0, WeasyPrint 70.0, pyHanko 0.32.0, pyhanko-certvalidator 0.29.0 e cryptography 43.0.3; a instalação da versão precisa atualizar as bibliotecas do servidor.
- **Login — tentativas erradas**: 5 senhas erradas seguidas fecham aquele e-mail, só para o endereço de onde vieram, por 15 minutos ("Muitas tentativas de acesso"), e a troca de senha não desfaz o bloqueio; a mensagem de falha é a mesma para e-mail sem conta, usuário inativo e senha errada (tabela `tentativas_login`, migration 098).
- **Login e recuperação de senha — limite no nginx**: os envios do login e da recuperação de senha têm limite de 10 por minuto por endereço, com folga de 10, e acima disso o servidor responde 429; o `nginx-http.conf` mudou e a instalação da versão recopia o arquivo como root.
- **Recuperação de senha — códigos**: a tela responde igual com ou sem conta para o e-mail; cada usuário recebe no máximo 3 códigos por hora, cada código novo invalida os anteriores e códigos com mais de um dia são apagados.
- **Perfil — e-mail de login e telefone**: trocar o e-mail de login ou o telefone no perfil pede a senha atual, porque os dois recebem o código de recuperação de senha; a tela de redefinir senha só atende a troca obrigatória e, fora dela, manda para Alterar senha.
- **Pessoas — telefone do próprio usuário**: o próprio usuário só troca o telefone no perfil; a edição de pessoa e de paciente, o vínculo na conversa e a mesclagem de cadastros recusam a troca do próprio telefone com uma mensagem que manda para o perfil.
- **Pessoas — dados de quem o profissional não atende**: na busca de pessoa, o profissional só acha pelo CPF, e só vê CPF e telefone, de quem ele atende; o aviso de cadastro duplicado não mostra o nome de quem ele não atende, e o consentimento de WhatsApp dessas pessoas é recusado.
- **Documentos — remoção**: só documento em rascunho pode ser removido; finalizado, assinado e cancelado são recusados também em pedido feito sem a tela.
- **Deploy — segredo de sessão**: a atualização confere o segredo de sessão do servidor antes de trocar o código e de reiniciar o serviço, e para quando ele está vazio, de exemplo ou curto, em vez de deixar o servidor fora do ar.

### Corrigido

- **Editor de texto — imagem e HTML**: imagem acima de 64 megapixels é recusada antes de ser aberta; o HTML do editor guarda só endereços de imagem sem volta de pasta e só as classes do próprio editor, e o PDF só lê arquivos das pastas do sistema.
- **Documentos — certificado ICP vencido**: o certificado conta como vencido desde o dia da validade, também de madrugada; com ele vencido, o botão "Assinar com ICP-Brasil" some, a assinatura é recusada antes de gerar o PDF e a importação recusa o certificado.
- **Documentos — validação de longo prazo**: os dados de validação de longo prazo entram só na assinatura com certificado da cadeia ICP-Brasil.
- **Webhooks — corpo grande**: pedido com corpo acima de 1 MiB é recusado antes da conferência da assinatura.
- **Pessoas — aviso de duplicidade**: o aviso de cadastro duplicado não marca como responsável quem teve o vínculo desfeito.
- **Usuários — troca de administrador**: a passagem da configuração de WhatsApp fica na auditoria, e a mensagem de recusa lista os conflitos com "e" antes do último.
- **Mensageria — hora do cancelamento**: a mensagem cancelada por falta de consentimento ou porque o número não está no WhatsApp fica com a hora do cancelamento.
- **Telas sem conexão — telefone e status**: o telefone e o status mostrados sem conexão passam a ser escapados.

---

## [1.84.0] — 2026-12-19

### Alterado

- **Segurança — segredo de sessão**: o sistema não inicia com `QUION_ADMIN_SECRET` vazio, de exemplo ou com menos de 32 caracteres, e o `setup-vps.sh` deixa o campo vazio em vez de gravar um texto de exemplo.
- **Segurança — política de conteúdo das telas**: as telas passam a sair com a política de segurança de conteúdo valendo, com o nonce conferido, em vez de só relatório; o aviso de bloqueio registra o modo, e um aviso só de relatório não esconde o bloqueio que vem depois.
- **Usuários — troca de administrador**: as empresas, a empresa ativa, a configuração de e-mail e as credenciais de pagamento de empresa passam ao novo administrador junto com o WhatsApp; a troca é recusada, sem mudar nada, quando os dois já têm WhatsApp, e-mail ou credencial de empresa ativa.

### Adicionado

- **Testes manuais — catálogo e rodada**: catálogo de casos de teste manual com verificador próprio, gerador de rodada de testes e guia do ambiente de teste com dados fictícios.
- **GitHub — Issues e pull requests**: formulários de Issue (defeito, melhoria, resultado de rodada) e modelo de pull request.

### Corrigido

- **Pessoas — telefone de quem tem usuário**: só a própria pessoa ou o administrador trocam o telefone de quem tem usuário (pessoa, paciente e vínculo na conversa).
- **Senha — código sem consentimento de WhatsApp**: o código de senha vai por e-mail quando a pessoa não tem consentimento de WhatsApp, em vez de a tela dizer que foi enviado.
- **Mensageria — telefone trocado**: a mensagem pendente passa para o telefone novo do cadastro, e o telefone apagado cancela a pendente.
- **Mensageria — revogação do consentimento**: a revogação vale para a pessoa, em qualquer número, até um consentimento dado de propósito; consentimento no mesmo segundo da revogação vale, e a revogação sem registro anterior fica gravada.
- **Mensageria — atendimento que já começou**: confirmação e lembrete só saem para atendimento que ainda vale; o reforço das 8h não recria o lembrete cancelado à mão, e o remarcado cancela as mensagens do atendimento.
- **Financeiro — cobrança em aberto**: enquanto o link do Asaas pode ser pago, o lançamento recusa mudar valor, vencimento ou pagador, a baixa manual e o cancelamento; a cobrança estornada no Asaas não trava o lançamento.
- **Pagamentos — resposta perdida do Asaas**: a cobrança criada sem resposta (tempo esgotado, erro do servidor ou resposta vazia) é procurada e cancelada no Asaas.
- **Telas — sessão encerrada**: com a sessão encerrada, um pedido de trecho da tela, ou o Voltar, leva a aba inteira ao login, em vez de mostrar o login dentro da tela.
- **Atendimento — dono da agenda**: as telas de agendamento usam o dono da agenda no Reaproveitar Horário, no responsável que não está mais apto e na duração padrão.
- **Atendimento — mudar só o fim**: mudar só o fim do atendimento não reenvia a confirmação.
- **Pacientes — responsável desvinculado**: o responsável desvinculado pode ser vinculado de novo.
- **WhatsApp — mensagem presa**: o log da mensagem presa mostra só o tipo do erro.

---

## [1.83.3] — 2026-12-15

### Corrigido

- **WhatsApp — vinculação de modelos**: a vinculação recusa o modelo que pede no envio um valor que a finalidade não manda (cabeçalho de texto com variável, cabeçalho de localização ou botão com variável, código ou cupom), e a sincronização desvincula o que já estava vinculado e cancela as mensagens dele que aguardavam na fila.
- **Implantação — pacote grande**: o pacote é descompactado em segundo plano e a tela espera o fim, sem cair no tempo limite do servidor; uma extração interrompida não é mais aproveitada pela metade.
- **Implantação — arquivos de lote**: a trava de um lote já terminado entra na limpeza dos arquivos de lote.
- **Editor de texto — imagem grande**: a imagem acima do limite é recusada no navegador, antes do envio, com o tamanho e o limite no aviso.
- **Telas — aviso de tamanho de arquivo**: o tamanho e o limite aparecem com até duas casas e nunca saem iguais quando o arquivo passa do limite.
- **Privacidade — texto do erro**: os logs de falhas de bibliotecas e serviços externos, a fila do WhatsApp, o resumo da importação e a falha de comunicação com a Brevo mostram só o tipo do erro, sem o texto, que podia trazer dados.
- **Operação — certificado dos servidores**: a conferência do certificado servido desiste em 15 segundos e informa quando o servidor não responde.

### Alterado

- **Documentação — instalação própria e restauração**: novo runbook para instalar e operar o QiON por conta própria; o runbook de restauração de backup ganha os passos que faltavam e a restauração de teste sem envio a pacientes.

---

## [1.83.2] — 2026-12-14

### Corrigido

- **WhatsApp — modelo desvinculado**: quando a sincronização desvincula um modelo, as mensagens dele que aguardavam na fila são canceladas, e o despachante não envia mensagem cancelada.
- **WhatsApp — token ilegível**: a tela de configuração do WhatsApp avisa quando a chave do servidor não consegue ler o token salvo, em vez de mostrar o módulo como ativo.
- **WhatsApp — cabeçalho de mídia**: o motivo da recusa de um modelo com cabeçalho de mídia cita também o GIF.
- **Financeiro — envio cancelado**: a tela do lançamento mostra a hora em que o envio da cobrança pelo WhatsApp foi cancelado.
- **Rotina diária de limpeza**: a falha de uma tarefa (expurgo LGPD, avisos de pagamento, pacotes temporários) não impede as outras no mesmo dia.

### Alterado

- **Dependências — versões mínimas**: FastAPI ≥ 0.137.2, WeasyPrint ≥ 63 e pytest-asyncio ≥ 1.3.0; a atualização dos servidores reinstala as dependências.

---

## [1.83.1] — 2026-12-13

### Alterado

- **Segurança — nonce na política de segurança das telas**: o cabeçalho `Content-Security-Policy-Report-Only` das telas passa a levar um nonce novo a cada página, para a Cloudflare marcar o script que injeta; a política continua só de relatório.

---

## [1.83.0] — 2026-12-12

### Adicionado

- **WhatsApp — conversa sem número**: o chat responde a quem escreveu só com nome de usuário (BSUID), pode pedir o número pelo botão da Meta e mostra o número que a pessoa compartilhou; os avisos de entrega e o aceite de documento guardam o BSUID (migration 097).
- **Financeiro — situação da cobrança**: a lista de lançamentos mostra a situação da cobrança, a tela do lançamento mostra o estado do envio pelo WhatsApp, e o administrador tem um link às credenciais de pagamento.
- **Pagamentos — limpeza dos avisos do Asaas**: os avisos do webhook já tratados há mais de 90 dias são apagados.

### Corrigido

- **Pagamentos — chave ilegível**: a credencial cuja chave não pode ser lida neste servidor não emite cobrança e aparece com um selo na lista de credenciais.
- **WhatsApp — vinculação de modelos**: os modelos de nova senha e de recuperar senha exigem o botão "Copiar código"; a vinculação confere o cabeçalho de documento e recusa cabeçalho de mídia que o envio não preenche.
- **WhatsApp — sincronização dos modelos**: a sincronização desvincula o modelo que deixou de atender à finalidade.
- **WhatsApp — troca de BSUID**: quando a pessoa troca de BSUID, as respostas já enviadas também passam para o novo.
- **WhatsApp — janela de 24 horas e avisos**: a janela pelo BSUID vale só para a conversa sem número, e os avisos do próprio WhatsApp não são usados para marcar a conversa como lida nem para responder.
- **Mensageria — Mensagens Recebidas**: a lista leva ao Chat (sem abrir a conversa) também quem escreveu sem número.

---

## [1.82.0] — 2026-12-12

### Adicionado

- **Implantação — pré-validador do pacote**: o pré-validador confere o `id_legado` e as datas dos arquivos 01, 07, 08, 09 e 10 antes da importação.

### Alterado

- **Dependências — nh3 0.3.0**: o servidor passa a exigir `nh3>=0.3.0` (antes `>=0.2.14`); a atualização reinstala as dependências.
- **Implantação — validação em segundo plano**: a validação do pacote de importação roda em segundo plano e, se passar de 20 segundos, abre a tela de acompanhamento em vez de cair no tempo limite do servidor; a validação é feita numa cópia do banco, sem travar as gravações das telas.
- **Implantação — hash do pacote com anexos**: o hash do pacote passa a incluir os anexos; um pacote com anexos validado na versão anterior precisa ser validado de novo.

### Corrigido

- **Implantação — importação interrompida**: um lote que ficou "em andamento" porque o processo parou passa a "falhou" na próxima importação ou na subida do sistema.
- **Implantação — anexos e espaço em disco**: a linha de anexo repetida no pacote é ignorada (sem gravar o arquivo duas vezes), e o espaço livre é conferido pelo tamanho descompactado, antes da leitura.
- **Implantação — erro na validação**: uma validação que falha em segundo plano responde com erro e fica registrada no log.
- **Telas — limite de tamanho no navegador**: certificado, logomarcas, assinatura e imagens da instalação são recusados no navegador quando passam do limite, antes do envio; o certificado tem limite de 1 MB também no servidor.
- **Telas — HTML rico**: o `style` do HTML rico só mantém propriedades que não buscam arquivo externo.
- **WhatsApp — número compartilhado no consentimento**: as telas de consentimento mostram o selo de número compartilhado com outras pessoas.
- **Calendário — evento de data fixa**: o padrão `MM-DD` do evento FIXO só aceita um dia que existe no mês.
- **Cadastros — pessoa jurídica**: nome fantasia, endereço e e-mail ficam com a mesma caixa (maiúsculas e minúsculas) pela tela e pela importação.
- **WhatsApp — despachante com banco ocupado**: as gravações depois do envio esperam pouco pelo banco e tentam de novo, um erro que não é de banco ocupado vai ao log com o identificador da mensagem, e a auditoria que falha não derruba o lote.
- **Arquivos — banco ocupado na gravação**: quando o banco está ocupado, o arquivo enviado é apagado em vez de ficar sem registro.
- **Sistema — tarefas de fundo**: o erro de uma tarefa de fundo vai ao log, e o encerramento do sistema espera todas terminarem.

---

## [1.81.2] — 2026-12-10

### Corrigido

- **WhatsApp — webhook pede nova entrega quando falha**: se a gravação da mensagem recebida ou a ação do botão falhar, o webhook responde com erro para a Meta entregar de novo, sem repetir o que já foi processado.
- **WhatsApp — auditoria do aviso de entrega**: o aviso de falha de entrega só é registrado na auditoria quando a mensagem muda.
- **Mensageria — filtro da auditoria**: o filtro da tela de auditoria do WhatsApp oferece todas as ações que o sistema grava.
- **Pagamentos — cobrança anterior**: ao limpar a cobrança, o registro da cobrança anterior guarda a última resposta do Asaas.
- **Acesso — 403 e 404**: agendamento, ficha e certificado de outro usuário respondem 403 (sem permissão), e paciente sem vínculo responde 404 em todas as rotas.
- **Telas — código fora do HTML**: os scripts e as ações das telas passam a vir de arquivos `.js`, sem código escrito no HTML, e a política de segurança de conteúdo (CSP, em modo só de relatório) libera estilo e fonte `data:`.
- **Segurança — cabeçalhos**: a página de erro interno e os arquivos de `/static/` servidos pelo nginx levam os cabeçalhos de segurança e a CSP; o cabeçalho `X-Frame-Options` passa a ser enviado.

---

## [1.81.1] — 2026-12-08

### Corrigido

- **Pagamentos e WhatsApp — banco ocupado depois da chamada externa**: ao limpar uma cobrança, ativar uma credencial do Asaas ou excluir um modelo do WhatsApp, se o banco estiver ocupado depois que o Asaas ou a Meta já agiu, a tela diz o que aconteceu lá (pela resposta do Asaas) e pede nova tentativa, e o ocorrido fica registrado no log.
- **Pagamentos — celular do pagador no Asaas**: o cliente do Asaas recebe o celular do pagador, exigido para estornar boleto; um celular já cadastrado lá não é trocado.
- **Pagamentos — status da cobrança anterior**: ao limpar a cobrança, o registro da cobrança anterior guarda o status que o lançamento já conhecia.
- **WhatsApp — resultado do envio**: quando o banco está ocupado depois do envio, o resultado é gravado com nova tentativa e, se ainda falhar, registrado no log, para que a mesma mensagem não saia duas vezes.
- **WhatsApp — webhook sem cifragem**: se a cifragem falhar, o corpo recebido pelo webhook não é mais gravado em texto puro.

---

## [1.81.0] — 2026-12-07

### Adicionado

- **Pagamentos — empresas e credenciais do Asaas**: o administrador cadastra as empresas de pagamento e as credenciais do Asaas por titular (pessoa física ou jurídica) em `/identity/pagamentos/empresas/` e `/identity/pagamentos/credenciais/`. Ao ativar uma credencial, o webhook é registrado na conta do Asaas; a troca de chave confere a conta e o ambiente e desliga a credencial até ser ativada de novo. Migrations 094 e 095.
- **Pagamentos — cobrança pelo Asaas**: a cobrança por link de pagamento é emitida na conta do Asaas do emissor do lançamento e pode ser enviada por mais de um canal (WhatsApp e e-mail). A confirmação do pagamento chega pelo webhook do Asaas, com um endereço por credencial, e dá baixa no lançamento.
- **Pagamentos — cobrança ligada por servidor**: a variável `QUION_COBRANCA_HABILITADA=true` no `.env` liga a cobrança por link de pagamento naquele servidor. Sem ela, a cobrança e as telas de pagamentos continuam desligadas, como antes.
- **Usuários — importar profissionais por CSV**: o administrador importa profissionais por um arquivo CSV em Usuários → Importar CSV (`/identity/usuarios/importar`). As linhas com erro são ignoradas e o profissional já cadastrado não é alterado.

### Corrigido

- **Deploy — SSH só por chave em servidor novo**: o servidor criado pelo provisionamento (`cloud-init`) e o preparado por `deploy/setup-vps.sh` recusam login por senha no SSH.
- **Deploy — estado do serviço no multicliente**: o deploy multicliente mostra o estado do `qion.service` depois do restart.

### Removido

- **Pagamentos — SumUp**: saem o adaptador, a tela de configuração e o webhook da SumUp, cuja API foi descontinuada e que nunca entrou em operação. A migration 096 apaga a tabela `usuario_pagamento_config`, das credenciais da SumUp.

---

## [1.80.0] — 2026-12-05

### Adicionado

- **Configurações — Identidade do sistema**: o administrador troca o nome do sistema, o ícone e o logotipo na tela própria `/identity/configuracoes/identidade`, com prévia e registro na auditoria. O que é gravado pela tela vale sobre `QUION_MARCA_NOME` e `QUION_MARCA_DIR`, e o card de Configurações mostra a situação da identidade. Migrations 091 a 093.
- **Implantação — origem dos dados e nova importação da mesma base**: cada base legada importada é uma origem com nome dado pelo administrador (no DE-PARA e na linha de comando), sem diferenciar maiúsculas nem acentos. Uma nova importação da mesma origem pula os registros que já entraram. Os lotes já executados viram a origem "Importação inicial". Migration 089.

### Corrigido

- **Implantação — telefone repetido e HTML entre aspas**: telefone que aparece em mais de 5 cadastros entra vazio, e o HTML guardado entre aspas simples entra sem elas, na implantação e na importação pelas telas (com aviso na prévia).
- **Implantação — linha de comando usa o nome da tela**: os e-mails e avisos da importação pela linha de comando usam o nome do sistema escolhido na tela, e não mais o do `.env`.
- **Mensageria — envio de WhatsApp com hora vazia ou passada sai na hora**: o envio não é mais recusado quando a hora preenchida no modal ficou para trás; hora vazia ou passada envia na hora, e só a hora futura programa o envio.
- **Imagens — assinatura e logomarca pelo conteúdo**: a imagem da assinatura e a da logomarca são aceitas pelo conteúdo do arquivo, e não pelo tipo informado pelo navegador.
- **Configurações — recusa dentro do card**: a recusa de um formulário aparece dentro do card que a causou (importação de dados, e-mail e certificado), e não no topo da tela.
- **POPs — órgão regulador ignora acento**: a lista de opções e a busca do órgão regulador não diferenciam acentos.

### Alterado

- **Configurações — importação de dados ligada pela tela**: o administrador liga e desliga a importação de dados no card "Importação de dados" de Configurações, com registro na auditoria. A variável `QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA` deixa de ser lida e a importação começa desligada em toda instância (migration 090): onde ela estava ligada pelo `.env`, ligar de novo pelo card.
- **Deploy — segredos no environment `producao`**: o job de deploy de `deploy-classico.yml` e `deploy-multicliente.yml` usa o environment `producao`, restrito à `main`, onde ficam a chave de deploy e os tokens da Cloudflare.
- **Publicação — bit de execução no snapshot**: o exportador do código grava o bit de execução dos scripts que o têm no repositório.

### Removido

- **Segurança — documentação automática da API**: `/docs`, `/redoc` e `/openapi.json` respondem 404 e deixam de expor o mapa de rotas sem login.

---

## [1.79.0] — 2026-12-03

### Adicionado

- **Segurança — política de segurança das telas em modo de relatório**: as telas saem com `Content-Security-Policy-Report-Only`. O navegador não bloqueia nada; quando algo da página fugiria da política, ele avisa a rota nova `POST /csp-relatorio` e o aviso vai ao journal do servidor, para leitura antes de a política passar a valer (`docs/runbook_monitoramento.md` §9).

### Corrigido

- **Privacidade — arquivo clínico e downloads sem cache no navegador**: anexos, PDFs de documentos e de POPs, imagens dos editores, a imagem da assinatura do profissional e os downloads da importação saem com `Cache-Control: private, no-store`, e não ficam guardados no navegador de quem os abriu.
- **PWA — service worker guarda só página e arquivo estático**: o service worker deixa de guardar outras respostas do servidor (como JSON e trechos de tela) e passa a usar o cache `v22`, que descarta o que as versões anteriores guardaram.
- **Datas — hora local do sistema em todas as telas**: datas e horas de agenda, painel, atendimento, mensageria, pacientes, POPs, certificados e importação usam a hora local da clínica. O ano do número de documento segue a hora local, e não mais a de Greenwich, na virada do ano.

### Alterado

- **Segurança — cabeçalhos em toda resposta**: toda resposta do app sai com `X-Content-Type-Options: nosniff`, `Referrer-Policy` e `Permissions-Policy`.
- **Servidores — rotação dos logs do backup e da manutenção**: os logs do backup e da manutenção do SQLite passam a ser rotacionados toda semana (`deploy/logrotate-qion.conf`), instalado pelo `setup-vps.sh` e pela criação de instância. Nos servidores já existentes, a instalação é feita à mão (`docs/runbook_monitoramento.md` §8.3).
- **Deploy clássico — envio apaga o que saiu do código**: o envio do cliente clássico apaga no servidor os arquivos que saíram do código, lista antes o que vai apagar e preserva o que só existe no servidor. A conferência de dono parte da raiz do código, e o cache da Cloudflare só é purgado quando o código foi enviado.
- **Provisionamento — DigitalOcean fora da oferta a cliente novo**: cliente novo é criado na Vultr; `deploy/provisionar_cliente.py` (DigitalOcean) fica para o suporte técnico das instâncias já existentes.

---

## [1.78.0] — 2026-12-02

### Corrigido

- **Desempenho — uma consulta lenta não para mais a instância**: as rotas que não esperam nada de fora passam a rodar fora do laço principal do servidor. Uma tela lenta (por exemplo, a agenda logo depois de uma importação grande) não deixa mais as outras telas esperando.
- **Implantação — banco reanalisado ao fim da importação**: ao terminar de gravar a importação, o banco atualiza as estatísticas de consulta, e as listas não ficam lentas por usar a estatística de antes da carga.
- **Implantação — ocorrências sem dado pessoal**: as ocorrências da importação (na tela, na tabela e no log do lote) deixam de trazer CPF, data de nascimento ou telefone no texto. A migration 088 tira esses dados das ocorrências já gravadas.
- **Listas — voltar mantém a lista de origem**: "Ver" no relatório de atendimentos volta ao relatório com os filtros; "Comparar" na lista de possíveis duplicidades volta à lista; "Responder" e "Cadastrar paciente" nas mensagens recebidas voltam às recebidas; as operadoras do Financeiro voltam à lista com a busca e a página.
- **Certificado ICP-Brasil — bundle só com as raízes oficiais**: a atualização mensal do bundle de certificados aceita só as raízes do ITI fixadas no código e não baixa mais sem conferir o certificado do site. A falha da tarefa mensal passa a avisar pelo heartbeat do backup.

### Alterado

- **Servidores — aviso de disco cheio e limite do journal**: o backup avisa pelo heartbeat quando o disco passa do limite, a manutenção do SQLite avisa quando falha, e o journal do sistema passa a ter tamanho máximo (`deploy/journald-qion.conf`). Nos servidores já existentes, o limite do journal é aplicado à mão (`docs/runbook_monitoramento.md` §8.1).
- **Deploy — nova tentativa e falha visível**: a criação de instância repete o `apt`, o clone e o `pip` quando falham por rede e mostra a falha quando não conseguem; o `ssh` dos scripts de deploy tem tempo máximo de conexão. O `setup-vps.sh` agenda o backup e a manutenção no crontab do usuário `qion`.

---

## [1.77.0] — 2026-11-30

### Corrigido

- **Login — Sair, Encerrar sessão e troca de senha valem para todas as cópias do cookie**: depois de sair, encerrar a sessão ou trocar a senha, uma cópia antiga do cookie de sessão (de outra aba, outro aparelho ou guardada antes) não entra mais. A migration 087 cria a coluna `usuarios.sessao_versao`.

### Alterado

- **Deploy — workflows sem root**: os workflows de deploy (`deploy-classico.yml` e `deploy-multicliente.yml`) entram nos servidores como o usuário `qion-ci`, com `sudo` restrito, e não mais como `root`. O script `deploy/criar-usuario-deploy.sh` cria esse usuário. Quando `deploy/nginx-http.conf` muda, o workflow para com erro e a configuração do nginx é atualizada como root, com `deploy/atualizar-nginx-conf.sh` (`docs/runbook_usuario_deploy.md`).

---

## [1.76.3] — 2026-11-29

### Corrigido

- **Telas — erro do servidor mostrado com o motivo**: o editor de documento e a ficha do prontuário avisam quando o modelo não carrega, em vez de não fazer nada. A agenda avisa quando os agendamentos ou o expediente e os feriados não carregam. Mover ou mudar a duração de um agendamento, reenviar a mensagem do agendamento e enviar o convite pelo WhatsApp mostram o motivo da falha e não dão mais o sucesso quando o pedido falhou.
- **Importação e detalhes do agendamento — resposta de erro fora da tela**: num erro do servidor ou com a sessão vencida, a análise e a importação de planilha mostram o aviso, e não mais o JSON cru nem a tela de login dentro da página. Com a sessão vencida, a área carregada nos detalhes do agendamento também mostra o aviso em vez da tela de login.
- **Implantação — criação de profissionais**: o administrador ativo é conferido de novo dentro da gravação, e a criação é recusada quando outro pedido desativou o administrador no meio dela.

---

## [1.76.2] — 2026-11-28

### Corrigido

- **Recusas — código pelo tipo**: registro inexistente responde "não encontrado" (404), falta de permissão 403 e conflito 409, em vez de 422. Vale para paciente, anexo, responsável, usuário, certificado, pessoa jurídica, lançamento, categoria, documento, modelo e mensagem, para anexo ou serviço que não é do agendamento e para duplicidade, mesclagem, ficha e agenda. O consentimento do WhatsApp de pessoa inexistente dá 404 sem gravar nada.
- **Pacientes — responsável principal**: só um dos responsáveis do próprio paciente pode ser marcado como principal.
- **Limites, datas e horas — aviso em vez de erro interno**: horários (inclusive o dia desmarcado e o formato HH:MM), agendamento, baixa e pagamentos conferem os limites do banco antes de gravar e mostram o aviso. As datas e horas dos formulários (agendar, mover e remarcar, vencimento e pagamento, data de envio da mensagem, evento do calendário e data de aquisição do anexo) são conferidas antes de gravar. Sexo e estado fora da lista dão a mensagem do próprio campo, e não a do CPF ou do CNPJ.
- **Formulários — volta com erro mantém o digitado**: a ficha do prontuário mantém o texto quando o envio falha, e o mapeamento de usuários da implantação volta com as escolhas. O erro no detalhe do lançamento mantém Voltar e Editar, o erro ao salvar o e-mail mostra o mesmo status do canal, o erro na fila mantém a data mínima, o número e a prévia, e o erro na categoria nova de POP mantém o título de categoria nova.
- **Mensageria — texto digitado mantido**: a resposta digitada no chat continua na tela quando a janela de 24 h fecha e volta quando ela reabre. O motivo da revogação do consentimento fica no modal até o resultado. Abrir a conversa pela lista não leva mais a busca nem o tamanho da página.
- **POPs — importação com célula vazia**: a célula vazia na planilha mantém o valor já gravado.
- **Agenda — converter em compromisso**: o motivo é acrescentado às observações do compromisso.
- **Pagamentos — forma de pagamento do gateway**: a forma fora da lista é gravada como "outros", e não mais como Pix.
- **Auditoria — detalhes em JSON**: listas e dicionários do registro de auditoria são gravados como JSON.

---

## [1.76.1] — 2026-11-27

### Corrigido

- **Agenda — remarcar leva os anexos**: remarcar um agendamento leva os anexos do agendamento antigo para o novo, com o registro na auditoria.
- **WhatsApp — gravação dos processos de fundo e do webhook**: os lembretes do dia seguinte, a sincronização de modelos, o download de mídia, a volta das mensagens presas na fila e o recebimento de mensagens, avisos de entrega e respostas a botões gravam cada um numa transação própria e conferem de novo, dentro dela, o que foi lido antes. O aceite de documento pelo WhatsApp e o seu registro de auditoria são gravados juntos.

---

## [1.76.0] — 2026-11-27

### Corrigido

- **Financeiro — pagamento de cobrança já limpa**: o link de uma cobrança limpa do lançamento continua válido no gateway, e o pagamento feito por ele agora dá baixa no lançamento ou, quando o lançamento já mudou, fica registrado no log do webhook com o aviso para conferir. A migration 086 cria a tabela `cobrancas_anteriores`.
- **Financeiro — editar lançamento mantém o pagador**: salvar a edição de um lançamento não apaga mais a pessoa pagadora.
- **Agenda — dado gravado mantido**: arrastar ou redimensionar um agendamento não apaga mais o convênio, e remarcar leva o convênio ao novo agendamento. Editar mantém a quantidade e o valor ajustados nos serviços e o serviço já lançado que foi inativado depois. Converter compromisso em atendimento mantém as observações.
- **Perfil, horários e pessoa jurídica — dado gravado mantido**: salvar o perfil não troca mais o e-mail do cadastro da pessoa pelo de login, o dia desmarcado nos horários guarda o horário anterior, e editar a pessoa jurídica não grava mais o país como "Brasil".
- **Documentos e POPs — dado gravado mantido**: importar modelos de documento por planilha mantém a fonte do cabeçalho de cada modelo, e editar um modelo de POP mantém o órgão regulador gravado com outra grafia (por exemplo, `anvisa`).
- **Ativar e desativar — estado pedido**: os botões de ativar e desativar de serviços (e a exibição na agenda), eventos e modelos de documento e de prontuário gravam o estado escolhido. Dois cliques seguidos ou duas abas abertas não invertem mais o estado.
- **Documentos — edição de documento de outro profissional**: a tentativa responde "sem permissão" em vez de reabrir o editor com o nome e o registro do dono.
- **Telas — recusa como página de aviso**: as recusas que ainda mostravam JSON ou texto técnico passam a mostrar o aviso do sistema.
- **Formulários — volta com erro mantém o digitado**: mais telas de agenda, calendário, serviços, financeiro, documentos, usuários, mensageria, POPs e pacientes voltam com o que foi enviado, inclusive o texto da busca no convite e no paciente novo.
- **Privacidade — dados pessoais fora do endereço e do navegador**: as telas do chat e o link do código de senha deixam de levar telefone, e-mail ou CPF na URL. O navegador deixa de guardar cópia das telas visitadas no histórico do htmx.
- **Mensageria — fila recusa o cadastro mesclado**: toda entrada da fila recusa o cadastro que saiu de uma mesclagem.
- **Pedidos ao mesmo tempo — conferência dentro da gravação**: login, código de verificação, redefinição de senha, convite, papel e transferência de administrador, configurações, financeiro, cobrança, documentos (inclusive número e código de verificação), assinatura ICP, prontuários, agenda, anexos, consentimento e envio do WhatsApp, importação e implantação conferem de novo, dentro da gravação, o que foi lido antes. Dois pedidos ao mesmo tempo não passam mais por uma regra que só um deles cumpre, como o limite de tentativas de login.
- **Arquivos e envios — só depois da gravação**: o PDF assinado e o de impressão, a logomarca e a assinatura, a miniatura de anexo e o e-mail do código de verificação só seguem depois da gravação confirmada, e a cobrança criada no gateway tem o lançamento, o valor e o pagador conferidos de novo antes de ser gravada. Uma falha não deixa mais arquivo órfão nem apaga o arquivo recém-gravado.

---

## [1.75.0] — 2026-11-25

### Adicionado

- **Pessoas — aviso de possível cadastro duplicado**: os formulários de pessoa e de paciente e os cadastros rápidos avisam, enquanto se digita, quando o CPF, o e-mail ou o telefone com o nome já estão em outro cadastro, com o motivo e o link para ele. O aviso não impede salvar.
- **Usuários — convite ligado a pessoa já cadastrada**: ao convidar, o administrador pode escolher a pessoa que já existe, e o aceite liga o acesso a esse cadastro em vez de criar outro. O convite mostra o aviso de duplicidade, também pelo telefone sozinho (motivo "mesmo telefone"). A migration 083 acrescenta `pessoa_id` em `convites_usuario`.
- **Pessoas — mesclagem de cadastros**: o administrador junta dois cadastros da mesma pessoa em "Mesclar", compara os dois lado a lado e escolhe o que fica. Atendimentos, prontuários, anexos, documentos, mensagens, lançamentos financeiros, consentimento do WhatsApp e responsabilidades do que sai passam para o que fica numa só operação. O cadastro que sai não é apagado: some das listas e das buscas, e o endereço dele leva ao que ficou. Depois da mesclagem, a tela mostra o resumo do que foi movido até o usuário fechar o aviso. A migration 084 acrescenta as marcas da mesclagem em `pessoas` e `pacientes`.
- **Pessoas — lista de possíveis duplicidades**: o administrador vê em `/pessoas/duplicidades` os pares de cadastros parecidos, com o motivo de cada par, e pode mesclar ou marcar "Não é duplicidade" (e desfazer a marca). A migration 085 cria a tabela `pessoas_nao_duplicadas`.

### Corrigido

- **Campos de busca — escolha apagada ao editar o texto**: em todos os campos de seleção por digitação (pessoa, responsável, paciente, profissional, operadora, documento, agendamento, financeiro e mensageria), mudar o texto depois de escolher apaga a escolha, e o servidor recusa a pessoa escolhida quando o texto da busca é de outra.
- **Cadastro mesclado — fora do sistema**: o cadastro que saiu da mesclagem não recebe mais as mensagens do WhatsApp pelo número nem aparece em "Este número também está em". As páginas pelo endereço antigo respondem "não encontrado", e os formulários, o chat (responder e vincular contato), o consentimento, o agendamento e o financeiro recusam o cadastro que saiu.
- **Formulários — volta com erro mantém o digitado**: a nova mensagem da fila mantém o profissional responsável, a pessoa escolhida e o nome exato do cadastro (inclusive com apóstrofo), sem ficar em "Salvando…". O novo agendamento mantém operadora, serviços, observações e tipo, o lançamento financeiro mantém a categoria, e o documento novo recusado volta ao editor com o aviso em vez de mostrar texto técnico. Campo limpo volta limpo, e o id de profissional ou paciente só volta junto com o nome.
- **Aplicativo instalado (PWA) — páginas de erro e cache**: com o service worker ativo, a página de erro volta a aparecer como página, e não como texto técnico. O service worker deixa de guardar os trechos de tela das listas e buscas (cache `v20`).
- **Pessoas — dados pessoais fora do endereço**: o aviso de possível duplicidade e a busca de pessoa dos campos de seleção recebem o texto por POST, e o CPF, o telefone e o e-mail digitados deixam de ir para a URL e para o registro de acesso.
- **Prontuários — ficha que já não pode ser salva ou assinada**: a tentativa mostra a página de aviso do sistema em vez de texto técnico.
- **Validação — mensagens em português**: os erros de campo obrigatório, de opção fora da lista e de tipo aparecem em português ("Valor inválido no campo …").
- **Mensageria — número de destino**: escolher uma pessoa sem telefone apaga o número da pessoa escolhida antes.
- **Pacientes — tela do paciente**: as observações mantêm as quebras de linha, a busca com pessoa já escolhida deixa de mostrar "None" no lugar do CPF e as ações do cabeçalho quebram linha em tela estreita.
- **Usuários — acesso em duplicidade**: "Tornar usuário", o convite pendente por e-mail e o contato pelo número são conferidos de novo dentro da gravação, e dois pedidos ao mesmo tempo não criam dois acessos ou dois contatos.
- **Cadastro rápido de pessoa — rolagem**: os modais de cadastro rápido rolam para mostrar a lista de possíveis duplicadas.

---

## [1.74.0] — 2026-11-24

### Adicionado

- **Galeria — vídeo**: a Galeria do perfil clínico mostra também vídeo `.mp4` (anexos diretos e anexos de atendimentos concluídos), com ícone no lugar da miniatura, e o botão "Visualizar" das listas abre o vídeo num tocador. O áudio recebido pelo WhatsApp e anexado como `.mp4` entra pela mesma regra.
- **Documentos — estado do envio pelo WhatsApp**: a tela do documento mostra o estado do último envio de cada finalidade: o cartão "Aceite pelo WhatsApp" (aceite registrado, aguardando aceite, envio não concluído ou envio programado) e o cartão "Envio pelo WhatsApp" (enviado, entregue, lido, envio não concluído ou envio programado).

### Corrigido

- **Modelos do WhatsApp — botão de link**: a vinculação recusa, com aviso na tela, o modelo de convite ou de cobrança cujo botão de link não termina em `/{{1}}` ou já traz `{{` antes dele, que gerava um link quebrado. A especificação passa a orientar a digitar só o começo do endereço no WhatsApp Manager.
- **Modelos do WhatsApp — lista inteira**: vincular a finalidade e excluir um modelo devolvem a lista de modelos inteira, e a tela deixa de ficar parada em "Salvando…" sem mostrar o aviso da ação.
- **Mensageria — texto "Modelos"**: "Templates" e "template" viram "Modelos" e "modelo" nas telas de mensageria, WhatsApp, fila, chat e documento.
- **Aplicativo instalado (PWA) — anexos**: o service worker deixa de interceptar a visualização e o download de anexos de paciente e de atendimento, que não ficam mais guardados no navegador. Sem conexão, esses arquivos não abrem.
- **Deploy — reset do ambiente de teste**: o runbook de reset de `app.qion.site` passa a incluir a pasta `uploads_wapp/` (mídia recebida pelo WhatsApp).

---

## [1.73.0] — 2026-11-23

### Adicionado

- **Chat do WhatsApp — mídia recebida**: áudio, vídeo, imagem e documento enviados pelo contato abrem no chat: áudio e vídeo com tocador, imagem em miniatura que abre ampliada e documento como link com o nome do arquivo, sempre com o link "Baixar". O QiON baixa o arquivo da Meta em segundo plano (a Meta guarda a mídia por 7 dias), mostra "Baixando o arquivo…" enquanto não terminou, e "Arquivo indisponível" quando o prazo passou. O arquivo fica guardado 90 dias, o mesmo prazo da mensagem. Figurinha continua fora. A migration 082 acrescenta as colunas da mídia em `wapp_mensagens_recebidas`.
- **Deploy — backup da mídia do WhatsApp**: o `backup.sh` passa a copiar a pasta `uploads_wapp/` (mídia recebida pelo WhatsApp) para o backup diário e o B2, e o runbook de restauração inclui a pasta.

---

## [1.72.0] — 2026-11-23

### Adicionado

- **Modelos — Salvar e Salvar e sair**: os formulários de modelo de Documento, de Ficha e de POP ganham os botões "Salvar e sair" (grava e volta à lista, na mesma busca e página) e "Salvar" (grava e permanece no modelo, com aviso de sucesso).
- **Deploy — nginx na atualização de versão**: a atualização de versão dos clientes recopia o `nginx-http.conf` e só recarrega o nginx se o `nginx -t` passar, voltando à cópia anterior se falhar.

### Corrigido

- **Formulários de edição — dados digitados preservados**: ao reabrir com erro de validação, o formulário mantém o que foi digitado em Pessoa, Serviço, Documento, Paciente, Evento do calendário, perfil do próprio usuário e nos modelos de Documento, de Ficha e de POP.
- **Modelos de POP — Novo não vira Editar**: o formulário de POP novo reaberto com erro continua como "Novo Modelo de POP", sem trocar o título para "Editar".
- **Listas — link Novo**: nas listas de modelos de Documento, de Ficha, de POP, de categorias de POP e de categorias financeiras, o link "Novo" leva a busca e a página da lista, para a volta cair onde estava.
- **Financeiro — links Despesa e Receita**: os links acompanham os filtros e a página da lista de Transações.
- **Documentos — título vem do tipo**: o título do documento e do PDF vem do tipo do modelo, e o campo do modelo passa a se chamar "Tipo", no singular.
- **Deploy — registro de tempo do nginx**: o `qion_timing` grava em `/var/log/nginx/qion_timing.log`, arquivo próprio, em vez de gravar cada requisição duas vezes no `access.log`.

---

## [1.71.0] — 2026-11-22

### Adicionado

- **Editor de texto — barra completa**: o editor dos documentos, modelos de documento, prontuários, modelos de prontuário e POPs passa a usar o Quill 2.0.3, com barra de formatação completa (fonte, tamanho, títulos, negrito, itálico, sublinhado, tachado, sobrescrito e subscrito, cor do texto, listas, recuo, alinhamento e limpar formatação) e dicas dos botões em português. A formatação aplicada aparece igual na tela e no PDF.
- **Editor de texto — imagem**: a imagem inserida no texto pode ser redimensionada, alinhada (esquerda, centro ou direita) e arrastada para outro ponto do texto, e o tamanho e o alinhamento saem iguais no PDF.
- **Editor de texto — tabela**: o editor ganha o botão de tabela para inserir e editar tabelas no texto. A tabela é mantida na limpeza do texto e sai igual na tela e no PDF.
- **Anexos — progresso do envio**: o envio de anexos mostra o andamento, confere o tamanho do arquivo no navegador antes de enviar e avisa quando o envio não termina.

### Corrigido

- **Aplicativo instalado (PWA) — páginas sem limite de 8 s**: o service worker deixa de abandonar a página que demora mais de 8 segundos para carregar e, quando serve a cópia guardada por falha de rede, avisa que a página é uma cópia.

---

## [1.70.0] — 2026-11-22

### Adicionado

- **Usuários — troca de papel**: o administrador troca o papel de um usuário ativo entre profissional e colaborador, pelo botão "Tornar Colaborador" ou "Tornar Profissional" na tela de detalhes do usuário. A troca pede confirmação, é registrada na auditoria e não vale para o administrador, cujo papel só muda pela transferência de administrador.
- **Acesso — mostrar a senha**: as telas de login, configuração inicial, aceite de convite, recuperação, redefinição e alteração de senha ganham o botão Mostrar/Ocultar no campo de senha.

### Corrigido

- **Usuários — transferência de administrador**: quem transfere o papel de administrador passa a ficar como colaborador (antes ficava como profissional), e a tela de confirmação avisa isso. A transferência também atualiza a data de atualização dos dois usuários.

---

## [1.69.1] — 2026-11-22

### Corrigido

- **Telas — nome e selo abaixo do título**: nas telas de detalhes do agendamento, de documentos da pessoa, de edição de documento, de horários de atendimento, de detalhes do usuário e de dados profissionais, o nome (ou o selo de situação) deixa de ficar na mesma linha do título e passa a aparecer logo abaixo dele, sem quebrar o título em telas estreitas.
- **Changelog — entrada 1.69.0**: o texto da entrada 1.69.0 sobre o Voltar da Ficha de Evolução foi corrigido para descrever o comportamento que a v1.69.0 já tinha.

---

## [1.69.0] — 2026-11-21

### Adicionado

- **Configurações — selo de situação nos cartões**: os cartões de Perfil, Empresa, Dados profissionais, Certificado digital, WhatsApp e E-mail mostram um selo com a situação (Completo, Incompleto, Não cadastrada, Não instalado, Válido, Vence em N dias, Vencido, Configurado, Não configurado ou Inválido). Quando o cadastro está incompleto ou a configuração é inválida, o selo diz o que falta.

### Corrigido

- **Ficha de Evolução — nome do paciente e Voltar**: o nome do paciente passa a aparecer abaixo do título nas telas da ficha, e a ficha nova sempre tem o botão Voltar, que leva à lista de fichas do atendimento quando ele já tem ficha e ao atendimento quando ainda não tem.
- **Cadastros — listas de Pessoas e de Pacientes**: o nome deixa de quebrar em duas linhas, o CPF aparece abaixo do nome e o número de telefone compartilhado por mais de um cadastro ganha um selo.

### Alterado

- **Cobrança via WhatsApp — desligada**: a API da SumUp foi descontinuada, então a cobrança por WhatsApp fica desligada até a cobrança pela Asaas funcionar. O cartão de configuração da cobrança em Configurações e o botão de cobrar na transação deixam de aparecer, e as rotas de configuração, de envio e de limpeza da cobrança respondem 404.

---

## [1.68.2] — 2026-11-21

### Corrigido

- **Encerramento — clientes da Brevo e da SumUp**: ao desligar ou reiniciar o serviço, a aplicação passa a fechar os clientes HTTP das integrações de e-mail (Brevo) e de pagamento (SumUp), em vez de deixar as conexões abertas.

---

## [1.68.1] — 2026-11-21

### Corrigido

- **Mensageria — chat sem mensagens futuras nem canceladas**: a lista de conversas e o histórico do chat deixam de mostrar a mensagem enviada pelo sistema que ainda está agendada para o futuro e a que foi cancelada antes de sair. A fila de mensagens continua mostrando tudo. No histórico, a ordem das bolhas passa a seguir a hora em que a mensagem saiu.
- **Ficha de Evolução — nome do paciente no editor**: o cabeçalho e o título da aba do editor da Ficha de Evolução passam a mostrar o nome do paciente.

---

## [1.68.0] — 2026-11-20

### Adicionado

- **Erros — página de erro do sistema**: pedido recusado ou inválido (acesso negado, registro inexistente, arquivo grande demais, ação não permitida) abre uma página de erro com o motivo e o caminho de volta, em vez de texto solto. Vale para atendimento, prontuário, calendário, documentos, cadastros, financeiro, POPs, mensagens, usuários, link de pagamento e a página `/sobre`. Nas telas que enviam dados sem recarregar, o aviso passa a mostrar o motivo da recusa.
- **E-mail — teste de envio e diagnóstico da Brevo**: em `/identity/configuracoes/email` o administrador envia um e-mail de teste e vê na tela o motivo de uma recusa da Brevo; a tela avisa quando a chave salva não pode ser lida neste servidor. A falha de entrega do código de verificação por e-mail passa a ficar no log do serviço (canal, código HTTP e mensagem da Brevo, sem a chave).

### Corrigido

- **Deploy — backup incremental dos arquivos**: `deploy/backup.sh` copia as pastas de arquivos (`anexos`, `uploads_perfil`, `documentos`, `uploads_editor`) com `rsync --link-dest`: a pasta do dia fica completa, mas arquivo igual ao do backup anterior vira hardlink e não ocupa disco de novo. No B2, os arquivos vão para o caminho fixo `arquivos/<pasta>/`, só com o que for novo ou alterado, e o banco continua na pasta do dia. O servidor precisa do `rsync` (o `setup-vps.sh` passa a instalá-lo; sem ele o script avisa e sai com erro depois de copiar o banco). Restauração e ciclo de vida do B2 em `docs/runbook_restore_backup.md` e `docs/runbook_deploy_producao_beta.md`.
- **Deploy — marca do cliente**: o backup diário copia a pasta da marca (`QUION_MARCA_DIR`) e o nginx dos modelos entrega os arquivos de marca pelo app, em vez de servir os oficiais direto do disco. Em servidor já provisionado, o ajuste do nginx só vale depois de sincronizar o `deploy/nginx.conf`.
- **Deploy — HSTS em `/sw.js` e `/static/`**: o cabeçalho `Strict-Transport-Security` passa a sair também nessas duas rotas nos modelos do nginx. Em servidor já provisionado, só vale depois de sincronizar o `deploy/nginx.conf`.
- **Interface — modal largo**: a variante larga do modal passa a aplicar a largura maior.
- **Profissional — busca de responsável**: para o papel profissional a busca de responsável não lista outros profissionais.

---

## [1.67.0] — 2026-11-17

### Adicionado

- **Sobre — página pública `/sobre`**: nova página, acessível sem login e com link no menu e na tela de login, com a versão, o suporte, o `NOTICE`, os textos da licença, dos componentes de terceiros e da marca, e o endereço do código-fonte. O endereço vem da nova variável `QUION_CODIGO_FONTE_URL` (opcional; vazia por padrão).
- **Anexos — STL, RAR e MP4 até 100 MB**: a tela de anexos e a importação do legado passam a aceitar arquivos STL, RAR e MP4 de até 100 MB cada. O nginx dos clientes aceita envio de até 110 MB (`client_max_body_size`); em servidor já provisionado, o limite novo só vale depois de sincronizar o `deploy/nginx.conf`.
- **Anexos — visualizador de imagens e PDF**: imagens e PDF abrem num visualizador na tela do agendamento, no Perfil Clínico e nos anexos do cadastro do paciente, sem baixar o arquivo.
- **Perfil Clínico — PDF na Galeria**: a Galeria passa a incluir os PDF e abre a prévia no navegador.

### Corrigido

- **Ficha de Evolução — ações do profissional responsável**: as ações da Ficha de Evolução passam a aparecer só para o profissional responsável pelo registro.

---

## [1.66.1] — 2026-11-14

### Corrigido

- **Deploy — backup das imagens do editor**: `deploy/backup.sh` passa a copiar a pasta `uploads_editor/` (imagens inseridas em prontuários e modelos), que ficava fora do backup diário. O restauro (`docs/runbook_restore_backup.md`) inclui a pasta.
- **Deploy — backup rodado como root**: ao rodar como root, o script devolve a pasta do dia ao dono de `/var/qion/backups` (`qion`), para que a execução seguinte como `qion` no mesmo dia não falhe ao regravar o banco. Se a pasta do dia já tiver itens sem permissão de escrita, o script para com mensagem clara em vez do erro do `sqlite3`.
- **Deploy — retenção do backup**: a poda de 30 dias passa a remover também as cópias avulsas com ponto (`AAAA-MM-DD.<sufixo>`); as de sufixo com hífen (`AAAA-MM-DD-pre-importacao`) seguem como guarda deliberada, removidas à mão.

---

## [1.66.0] — 2026-11-13

### Adicionado

- **Agenda — tocar no horário vazio**: no celular e no tablet, tocar num horário vazio da Agenda abre o novo agendamento com data e hora preenchidas, como o clique no computador. Antes o toque era ignorado.
- **Agendamento — tela para celular**: a tela do agendamento (detalhes e formulário) passa a se adaptar ao celular, com o botão "Tirar foto" para anexar uma foto tirada pela câmera.

### Alterado

- **Agendamento — serviços e anexos no celular**: as tabelas de serviços e de anexos viram cartões em telas estreitas.

---

## [1.65.3] — 2026-11-13

### Corrigido

- **Importação — data e hora dos agendamentos no formato da Agenda**: a importação do legado passa a gravar `data_hora_inicio` e `data_hora_fim` como `AAAA-MM-DDTHH:MM`, o formato da tela da Agenda. Antes, o agendamento importado (gravado com espaço e segundos) sumia da visão Dia, a do celular, e não contava na checagem de conflito de horário. A migration `081` converte os agendamentos já gravados, sem alterar o schema.
- **Agenda — arrastar e redimensionar**: arrastar e redimensionar um agendamento passam a gravar data e hora sem segundos, no mesmo formato da tela.
- **Perfil Clínico — documento importado**: o botão "Ver" do documento importado abre em nova aba.

### Alterado

- **Deploy — conferência após atualizar clientes Vultr**: `deploy/atualizar_clientes_vultr.py` passa a conferir `/identity/login` em vez de `/api/health`, rota que o QiON não tem.

---

## [1.65.2] — 2026-11-12

### Corrigido

- **Perfil Clínico — acesso do profissional aos dados do paciente**: o profissional que abre o Perfil Clínico de um paciente (por ter ao menos um agendamento próprio com ele) passa a ver os dados de todos os profissionais desse paciente: abre o documento de outro profissional em modo só leitura, com o PDF e o PDF assinado, e vê a miniatura e baixa os anexos de agendamento nas abas Arquivos e Galeria. Enviar e remover anexo seguem só do dono da agenda, do colaborador e do administrador.
- **Perfil Clínico — Galeria**: o botão "Ver agendamento" do visualizador só aparece para quem pode abrir a tela do atendimento (dono da agenda, colaborador e administrador).

---

## [1.65.1] — 2026-11-12

### Corrigido

- **Documentos — permissões por papel**: o colaborador e o administrador passam a editar e a enviar por WhatsApp o documento de outro profissional, e o administrador passa a reabri-lo; finalizar e assinar com certificado ICP continuam só do profissional responsável. As telas e as rotas seguem a mesma planilha: a lista mostra "Editar" e "Ver" nos rascunhos que o papel pode editar, e a tela do documento só oferece as ações permitidas.

### Alterado

- **Documentação — contrato, proposta, manual de exportação e README**: contrato e proposta comercial passam a citar a licença pública, a marca e os fornecedores do site; o manual de exportação do legado diz que a agenda futura importada gera só o lembrete da véspera, sem a mensagem de confirmação; o README passa a citar a tela do código de verificação (`/identity/recuperar-senha/codigo`).

---

## [1.65.0] — 2026-11-10

### Adicionado

- **Identidade — tela para usar o código de verificação**: nova tela `GET /recuperar-senha/codigo` para informar o código recebido na redefinição de senha; o e-mail do código passa a trazer também um link para ela.
- **Interface — usuário conectado e unidade no menu**: o nome do usuário conectado e a unidade aparecem no rodapé do menu lateral e na barra do celular.
- **Documentos — importados com filtro e selo próprios**: os documentos importados do legado ganham filtro e selo próprios nas listas e mostram a data original.

### Corrigido

- **Identidade — canal real do código de verificação**: o código de verificação informa o canal pelo qual foi de fato enviado (WhatsApp ou e-mail).
- **Prontuários — ficha de evolução**: salvar e assinar ficam no cabeçalho da ficha, finalizar não perde mais o texto digitado e os botões do aviso de texto não salvo seguem o padrão do sistema.
- **Atendimento — iniciar pelo dono da agenda**: iniciar o atendimento pelo dono da agenda abre a ficha de evolução.
- **Documentos — assinatura ICP e PDF**: a assinatura ICP avisa que está processando e não falha no clique repetido; o PDF mostra os QR Codes lado a lado, com 2 cm, e a assinatura menor.
- **Pessoas — celular sem o 9 e telefone de outro país**: o cadastro aceita celular sem o 9 e telefone de outro país.
- **Implantação — celular sem o 9 e lembrete da agenda importada**: o celular sem o 9 importado é gravado com o 9, e a importação enfileira lembrete só para a agenda futura.
- **Painel — documentos importados**: os documentos importados são contados à parte no painel inicial, pela data de emissão.

---

## [1.64.0] — 2026-11-10

### Adicionado

- **Marca — nome e arquivos configuráveis para forks**: `QUION_MARCA_NOME` e `QUION_SUPORTE_NOME` trocam o nome do sistema e do suporte exibidos nas telas, nos PDFs, nos e-mails e no manifesto da PWA (lidos na hora do uso), e `QUION_MARCA_DIR` aponta uma pasta com os arquivos de marca que substitui `app/static/img/marca/`. Sem as variáveis, o nome continua QiON.
- **Conformidade — regras LC4 e LC5 no verificador de licenciamento**: `scripts/check_licenca_conformance.py` passa a acusar nome de marca fixo em template, `sw.js` e texto de `app/**/*.py`.
- **Implantação — anexos não citados e chave do registro no pré-validador**: `scripts/pre_validar_pacote_implantacao.py` conta e retira os anexos que nenhuma linha do pacote cita e mostra a chave do registro nas mensagens de erro.

### Corrigido

- **Usuários — convite pelo WhatsApp**: o convite passa a ser gravado na fila de envio com commit e registro de auditoria; antes a gravação na fila não era confirmada nem auditada.

### Alterado

- **Marca — arquivos de marca em pasta única**: favicon, ícones da PWA e logotipos passam a viver em `app/static/img/marca/`, e o `/manifest.webmanifest` é gerado pela aplicação. Os caminhos antigos `/static/favicon.*` e `/static/icon-*.png` deixam de existir.
- **Documentação — importação de legado**: runbook e roteiros descrevem as rodadas R2 das instâncias, o corte de 125 s, a execução em segundo plano, o nome repetido e a revisão dos SQLs de exportação.

---

## [1.63.0] — 2026-11-06

### Adicionado

- **Licenciamento — AGPL-3.0-or-later e documentos de comunidade**: o código passa a ser licenciado sob a AGPL-3.0-or-later, com a licença de cada arquivo declarada em `REUSE.toml`, os textos em `LICENSES/`, `NOTICE`, `THIRD_PARTY_NOTICES.md`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md` e `SECURITY.md`. A política está em `docs/licenciamento.md`.
- **Conformidade — verificador de licenciamento (LC1–LC3)**: novo `scripts/check_licenca_conformance.py`, executado por `scripts/check_conformance.py`, confere os arquivos de licença, a declaração de licença de todo arquivo rastreado e a ausência de recurso de terceiros carregado de CDN.

### Alterado

- **Interface — HTMX e Font Awesome servidos pela própria aplicação**: o HTMX 1.9.12 e o Font Awesome 6.7.2 (CSS e fontes) passam a vir de `app/static/vendor/`, em vez de CDN, e o `sw.js` deixa de tratar recursos de CDN (cache do shell na v15). A tela pública de verificação de documentos também deixa de carregar recurso externo.
- **Testes — pasta de dados isolada por teste**: a suíte aponta `QUION_DATA_DIR` para uma pasta temporária em cada teste, de modo que nenhum teste lê ou grava a pasta de dados real e as falhas que só apareciam com `pytest -n auto` deixam de ocorrer.
- **Documentação — importação de legado e README**: o runbook e os manuais da importação descrevem o 7-Zip, a lista de profissionais e o WhatsApp na importação, e o README traz a licença, a implantação por conta de cliente e a descontinuação da SumUp.

---

## [1.62.0] — 2026-11-05

### Adicionado

- **Implantação — descarte autorizado das linhas com erro (migration 080)**: na tela do diagnóstico, o administrador descarta as linhas com erro do pacote (e o que depende delas) informando quem na clínica autorizou. O servidor continua exigindo zero erro para executar; o descarte fica registrado em `implantacao_descartes` com as linhas como estavam no arquivo, para corrigir e importar depois. Novas rotas `POST /implantacao/pacotes/{uuid}/diagnostico/{lote_id}/descartar` e `GET /implantacao/descartes/{descarte_id}/linhas.zip`.
- **Implantação — criação dos profissionais antes do DE-PARA**: novo `scripts/criar_profissionais_implantacao.py` cria os profissionais da lista do pacote, com simulação por padrão e `--executar` para gravar.
- **Implantação — extensão dos anexos pelo conteúdo**: novo `scripts/corrigir_extensao_anexos_pacote.py` grava a extensão dos anexos pelo conteúdo real do arquivo nos arquivos 06 e 10 do pacote.
- **Implantação — novas regras do pré-validador**: `scripts/pre_validar_pacote_implantacao.py` acusa paciente repetido no 02, fim do agendamento que não é posterior ao início no 04, `id_legado` vazio no 02 e no 04, e `id_legado` repetido e data inválida no 04.

### Alterado

- **Implantação — aviso de processamento no DE-PARA**: ao validar, o botão passa a "Processando…" e fica travado até a resposta, para a tela não parecer travada nem validar duas vezes.
- **Documentação — importação de legado**: o runbook, o manual de implantação e o manual de exportação descrevem a regra do zero erro com descarte autorizado, a criação dos profissionais, a extensão dos anexos e as regras novas do pré-validador.

---

## [1.61.0] — 2026-11-03

### Adicionado

- **Implantação — tela de envio do pacote em partes, com retomada**: nova rota `GET /implantacao/pacotes` com a tela para enviar o pacote de migração em partes; o envio interrompido é retomado de onde parou.
- **Implantação — ocorrência com tipo, sem valores do pacote (migration 078)**: a ocorrência passa a ter um tipo, que agrupa o diagnóstico e é o que vai no CSV para quem exporta; a mensagem, com CPF e nomes de arquivo, continua só na tela do administrador. Ocorrências gravadas antes ficam sem tipo.
- **Documentos — documento importado do sistema anterior é somente leitura (migration 079)**: o documento vindo da importação de legado aparece com o selo "Importado" e não pode ser finalizado, editado nem removido; o original assinado fica guardado pela clínica.
- **Implantação — pré-validador do pacote para quem exporta**: novo `scripts/pre_validar_pacote_implantacao.py` confere o pacote antes do envio, e o `docs/manual_exportacao_legado.md` orienta quem gera o pacote do sistema anterior.

### Corrigido

- **Implantação — título e observações em texto**: título de documento e observações de agendamento vindos do legado perdem as tags HTML, imagens com endereço externo ou embutido são removidas do conteúdo importado, e o conteúdo com linha horizontal (`<hr>`) gera aviso para conferir se o rodapé do sistema antigo veio junto.
- **Implantação — aviso de telefone inválido**: o aviso aparece uma vez por pessoa, em vez de repetir por linha.
- **Implantação — mapeamento de usuários**: a lista de sugestões do DE-PARA de usuários fica visível, em vez de sair da área visível da tela.
- **Implantação — e-mail de falha**: o e-mail leva só o tipo da falha, sem o detalhe do pacote, e a mensagem de espaço insuficiente em disco termina com ponto final.
- **Documentos — imagens de perfil dos modelos**: a limpeza do HTML mantém o `src` e o estilo das imagens de assinatura e de logomarca nos modelos.

### Alterado

- **Documentação — importação de legado**: a especificação, o manual de implantação, o runbook e os roteiros por cliente passam a descrever o envio em partes, o pré-validador, a assessoria da equipe QiON como exceção à regra 4 do runbook e o documento importado somente leitura.

---

## [1.60.0] — 2026-11-03

### Adicionado

- **Implantação — contagens e ocorrências agrupadas no diagnóstico (#118, #119, #120)**: a tela do diagnóstico do dry-run mostra as contagens por entidade e os totais de comunicação, e agrupa as ocorrências por tipo de problema, em vez de uma lista única.
- **Implantação — CSV das ocorrências**: nova rota `GET /implantacao/pacotes/{uuid}/diagnostico/{lote_id}/ocorrencias.csv` baixa todas as ocorrências do diagnóstico em CSV.
- **Implantação — registros e arquivos por usuário legado no mapeamento**: a tela de mapeamento de usuários passa a mostrar quantos registros e arquivos cada usuário do sistema legado tem.

### Corrigido

- **Segurança — HTML rico de prontuários, documentos, modelos e POPs**: o conteúdo é limpo (`nh3`, lista de tags permitidas) ao gravar, na importação de legado e antes de ser entregue ao editor de texto rico, o que fecha a injeção de HTML por pacote importado ou por conteúdo colado.
- **Implantação — anexos fora do pacote**: o `arquivo_origem` de anexos de pacientes e de agendamentos fica confinado à subpasta `anexos/` do pacote; caminho absoluto ou com `..` é recusado com ocorrência de erro.
- **Implantação — arquivos CSV**: o limite de 16 MB vale por campo, e o parser lista todas as linhas com número de colunas errado, em vez de parar na primeira.
- **Implantação — datas, horas, valores e serviços**: datas e horas passam a ser validadas como reais no formato ISO em todos os arquivos; valor não finito, código de serviço repetido (com outra descrição vira erro; com a mesma, a linha é ignorada com aviso) e prontuário de paciente diferente do agendamento viram ocorrência em vez de dado incorreto.
- **Implantação — pessoas**: CPF, sexo, UF e endereço são normalizados como no cadastro (CPF com dígito inválido entra só com os dígitos e gera aviso), e o nome da pessoa importada fica em maiúsculas como no cadastro.
- **Implantação — anexo não encontrado**: a mensagem aponta o arquivo existente com nome parecido, quando a diferença é de maiúsculas ou acentos.

---

## [1.59.1] — 2026-11-02

### Corrigido

- **WhatsApp — webhook com um App da Meta para vários números (#116)**: cada instância passa a ignorar os eventos de mensagem e de status cujo `phone_number_id` é de outro número, em vez de gravá-los como se fossem do número configurado nela.

### Alterado

- **Documentação — WhatsApp com várias unidades (#117)**: o manual de implantação do WhatsApp (`docs/manual_implantacao_whatsapp_meta.md`) passa a descrever o webhook por número para o cliente com mais de uma unidade; os runbooks de deploy, segredos e restore trocam nomes de clientes por termos genéricos, e o detalhe por cliente fica em `docs/clientes/` (#115).

---

## [1.59.0] — 2026-10-31

### Adicionado

- **WhatsApp — vincular a conversa a um cadastro existente (#107)**: na conversa de um número ainda não cadastrado, o chat passa a oferecer a busca de uma pessoa já cadastrada e o vínculo do número a ela, sem criar outro cadastro (rotas `GET /mensageria/chat/vincular-contato`, `GET /mensageria/chat/vincular-contato/buscar` e `POST /mensageria/chat/vincular-contato`).
- **WhatsApp — número de mais de uma pessoa (#107, #111)**: o chat, as listas de pessoas e de pacientes, os responsáveis, o perfil clínico e o agendamento avisam quando o mesmo número pertence a mais de uma pessoa.
- **WhatsApp — consentimento ao trocar o telefone (#107, #111)**: ao informar ou trocar o telefone de uma pessoa, o consentimento do cadastro passa a ser registrado para o número novo, sem desfazer uma revogação já feita. O mesmo vale para o telefone do usuário, no primeiro acesso, no convite e no perfil.
- **Implantação — consentimento na importação de pessoas (#113)**: toda pessoa importada com telefone, e não só o paciente, passa a receber o registro de consentimento de WhatsApp.

### Corrigido

- **WhatsApp — templates (#108)**: o envio escolhe o template aprovado pelo idioma pedido (depois `pt_BR` e a ordem alfabética) quando o mesmo nome existe em mais de um idioma; a sincronização grava o WABA de cada template e deixa de falhar com status da Meta fora do conjunto aceito (`IN_APPEAL` e `LIMIT_EXCEEDED` entram como rejeitado, `ARCHIVED` como pausado).
- **WhatsApp — chat (#106)**: a busca de conversas encontra o número também pelo nome do perfil; a conversa sem nome mostra `#` no avatar, em vez do primeiro caractere do número; o histórico de uma pessoa inclui as mensagens recebidas do número antigo dela.
- **Mensagens de erro de validação (#109)**: as mensagens deixam de aparecer com o prefixo "Value error, " em calendário, documentos, financeiro, identidade, usuários, mensageria, pessoas, POPs, prontuários e serviços.
- **Deploy — cliente clássico (#105)**: o workflow `deploy-classico.yml` recusa a atualização de uma instância de cliente que tem Git em `/opt/qion` (ela usa `deploy-multicliente.yml`), em vez de sobrescrevê-la por `rsync`.

---

## [1.58.0] — 2026-10-30

### Adicionado

- **WhatsApp — confirmação de leitura na Meta (#104)**: abrir uma conversa no chat marca como lida, na Meta, a última mensagem não lida dela, e quem escreveu passa a ver a mensagem como lida no WhatsApp.
- **WhatsApp — BSUID de quem escreve (#103)**: o webhook grava o identificador de usuário (BSUID) de cada mensagem recebida, também quando o número vem junto (migration `077_wapp_recebidas_bsuid.sql`, aditiva; as mensagens anteriores ficam sem BSUID).

### Corrigido

- **WhatsApp — quem chega sem número (#103)**: quem usa nome de usuário no WhatsApp e escreve sem o número passa a ter a própria conversa, separada pelo BSUID, e a lista de Mensagens Recebidas mostra "Sem número" (com o nome do perfil, quando houver) no lugar do número vazio.

---

## [1.57.1] — 2026-10-30

### Corrigido

- **Telas — hora de Brasília nas colunas gravadas em UTC (#102)**: as telas de documentos, auditoria, convites, fila e chat de mensageria, opt-in, evolução, mensagens e agendamentos do perfil clínico mostravam a hora UTC do banco; passam a mostrar a hora de Brasília.
- **Filtros por período — limites do dia em Brasília (#102)**: os filtros de data de início e fim de documentos, auditoria e mensageria passam a considerar o dia inteiro em Brasília (antes comparavam com a data UTC: incluíam as últimas 3 horas do dia anterior ao início e deixavam de fora as últimas 3 horas do dia final).

---

## [1.57.0] — 2026-10-29

### Corrigido

- **WhatsApp — mensagens enviadas sem pessoa (#101)**: ao cadastrar um número, as mensagens enviadas antes do cadastro (respostas dentro da janela de 24 h) passam a ser ligadas à pessoa, como já ocorria com as recebidas; a conversa deixa de aparecer separada como "Não cadastrado". A migration `076_mensagem_fila_vincular_pessoa.sql` faz o mesmo para as mensagens antigas, com e sem o nono dígito, e não altera as que ainda estão na fila.

---

## [1.56.0] — 2026-10-29

### Adicionado

- **WhatsApp — salvar contato a partir do chat (#100)**: na conversa de um número ainda não cadastrado, o botão "Salvar contato" abre um modal para cadastrar a pessoa já com o número e o nome do perfil informado pelo WhatsApp, e a conversa passa a ser dela (rotas `GET`/`POST /mensageria/chat/salvar-contato`).
- **WhatsApp — nome do perfil nas mensagens recebidas (#100)**: o webhook grava o nome do perfil do remetente e a lista e o painel do chat o exibem para números não cadastrados (migration `075_wapp_recebidas_perfil_nome.sql`, aditiva).

---

## [1.55.2] — 2026-10-29

### Corrigido

- **WhatsApp — consentimento (opt-in) no modal (#99)**: o widget de consentimento deixa de ter formulário próprio, o que quebrava o modal quando aberto dentro de outro formulário.
- **WhatsApp — chat (#99)**: o refresh automático do chat troca só a lista de mensagens e preserva o texto que está sendo digitado.

---

## [1.55.1] — 2026-10-29

### Corrigido

- **WhatsApp — fila e lembretes pela hora do app (#98)**: a fila de envio, o reagendamento depois de uma falha e os lembretes do dia seguinte passam a comparar com a hora do app (`agora()`), e não mais com a hora UTC do SQLite; o lembrete das 08:00 dispara na hora de Brasília.
- **Deploy — fuso dos servidores (#98)**: `setup-vps.sh` e o `cloud-init` colocam o servidor em `America/Sao_Paulo` e reiniciam o `cron`; o crontab do `qion` nos clientes passa a `0 3` (backup), `0 4` (semanal) e `30 4` (mensal), os mesmos horários reais de antes.

### Alterado

- **Documentação — runbooks (#98)**: "Fuso horário do servidor" no runbook multicliente e Fase 7 do runbook beta com o fuso `America/Sao_Paulo` e o horário do check do Healthchecks.

### Alterações operacionais

- **Fuso `America/Sao_Paulo` nos servidores já criados**: ao instalar esta versão, cada servidor já criado passa para o fuso `America/Sao_Paulo`, e o QiON lê a hora do servidor na agenda, nos lembretes e na fila do WhatsApp. Em cada cliente multicliente, como root: `timedatectl set-timezone America/Sao_Paulo`, ajustar o crontab do `qion` para `0 3` (backup), `0 4` (semanal) e `30 4` (mensal) e rodar `systemctl restart cron qion`; o procedimento está em "Fuso horário do servidor" de `docs/runbook_deploy_multicliente.md`. No `app.qion.site`, o procedimento está na Fase 7 de `docs/runbook_deploy_producao_beta.md`.
- **Healthchecks — agenda do check de backup**: com o aviso de backup ligado, trocar no Healthchecks a agenda de cada check para `0 3 * * *` com o fuso `America/Sao_Paulo`, na mesma hora da troca do fuso do servidor.

---

## [1.55.0] — 2026-10-28

### Adicionado

- **WhatsApp — templates por nome e idioma (#87)**: a sincronização com a Meta mantém um template por nome e idioma (migration 070), remove os ausentes da Meta que não tinham finalidade e permite excluir um template na Meta e no QiON; o contador de templates é atualizado.
- **WhatsApp — entrega e leitura (#88)**: cada mensagem enviada mostra o status de entrega e de leitura (migration 072); o chat marca as mensagens não lidas (migration 073) e o botão WhatsApp ganha um contador global de não lidas (`GET /mensageria/chat/nao-lidas`).
- **WhatsApp — números não cadastrados (#88)**: as recebidas de número com `+` e nono dígito passam a casar com o cadastro (migration 071), e há atalho para cadastrar quem ainda não existe em Pessoas.
- **Deploy — remoção de cliente (#93)**: `deploy/desprovisionar_cliente.py` remove a instância de um cliente, com planejamento sem `--executar`, aprovação e teto; `listar_clientes_provedores.py` e o provisionamento passam a listar Custom Hostnames, registros DNS e deploy keys.
- **Deploy — aviso de backup parado (#94)**: `backup.sh` avisa o Healthchecks no sucesso e envia `/fail` quando o envio ao B2 falha; a URL de ping fica em `/etc/qion/backup-heartbeat.url` e, sem o arquivo, não há aviso.

### Corrigido

- **WhatsApp — recebidas (#89, #90)**: tipo de mensagem recebida fora do CHECK é gravado como `unknown`; recebida sem texto mostra o tipo e guarda reação e resposta de botão; cadastro e edição em Pessoas ligam as mensagens já recebidas.
- **WhatsApp — número e consentimento (#90)**: resposta a celular sem o nono dígito usa o número como a Meta mandou; o consentimento é comparado pela chave do número em qualquer formato; o telefone é gravado em E.164 no primeiro acesso, no convite, no perfil e na importação (migration 074).
- **Deploy — envio de código e agendamento (#91)**: o envio do clássico usa o dono `qion`, o deploy para com mensagem clara antes do checkout, o agendamento do ICP falha de forma visível e a pasta morta `/var/qion/files` deixa de existir.
- **Deploy — setup-vps (#92)**: `setup-vps.sh` não copia mais `backup.sh` e `manutencao-sqlite.sh` sobre eles mesmos.
- **Deploy — destino do B2 (#97)**: `backup.sh` deixa de usar o bucket fixo `qion-backup` e lê o destino em `/etc/qion/b2-destino`, no formato `<bucket>` ou `<bucket>/<pasta>`, com bucket `qion-backup-<conta>` e pasta por instância.

### Alterado

- **Documentação — runbooks (#91, #92, #93, #94, #95, #96)**: Fase 7.1 (destino do B2) e Fase 7.2 só com B2, chave do B2 pela API v3, aviso de backup parado no Healthchecks, Fase 6 com `desprovisionar_cliente.py`, código de primeiro acesso, 3 regras de alerta e nota do túnel do WhatsApp; `.env` do runbook beta sem `QUION_WAPP_*` e com as permissões do token.
- **Desenvolvimento — prompts (#87 a #97)**: prompts dos itens desta release arquivados em `docs/archive/`; `CLAUDE.md` inclui `desprovisionar_cliente.py` nas chamadas à API de provedor e exige aprovação do plano também na remoção.

### Alterações operacionais

- **Backup — `/etc/qion/b2-destino` obrigatório**: ao instalar esta versão, cada servidor precisa do arquivo `/etc/qion/b2-destino` (passo 5 da Fase 7.1 de `docs/runbook_deploy_producao_beta.md`) antes do próximo backup. Sem ele, o envio ao B2 para, o backup fica só local e o Healthchecks recebe `/fail`.
- **Migrations 070 a 074**: rodam sozinhas no primeiro start da versão; confirmar após o restart.

---

## [1.54.0] — 2026-10-23

### Adicionado

- **Identidade — código de primeiro acesso**: `/identity/setup` passa a exigir um código de uso único; o `.env` guarda só o hash SHA-256 em `QUION_PRIMEIRO_ACESSO_HASH` e a migration 069 (`primeiro_acesso_codigos_usados`) impede reuso. Os provisionadores geram o código e gravam só o hash; os runbooks de provisionamento, importação e reset foram atualizados (#83).
- **WhatsApp — card nas Configurações**: as credenciais da Meta passam a ser cadastradas só pelo card em `/identity/configuracoes`; a lista de templates é atualizada ao sincronizar, e o parâmetro `{{4}}` dos templates usa o administrador ativo, em uma linha e sem quebra no corpo da mensagem (#82).
- **Deploy — Origin CA em host existente**: `deploy/instalar_origin_ca.py` instala e rotaciona o Origin CA no servidor clássico (`app.qion.site`); `setup-vps.sh` e `nginx.conf` deixam de usar Let's Encrypt, e `configurar-firewall-cliente.sh` apaga as faixas da Cloudflare retiradas (#61).
- **Deploy — certificado Origin CA por cliente**: o provisionador emite o certificado de cada instância, e o `bootcmd` do cloud-init passa a funcionar em `/bin/sh` (dash) (#52).
- **Deploy — conta de provedor por cliente**: o cofre de operação é lido por conta; o cloud-init não exige mais snapshot, `listar_clientes_provedores.py` lista as instâncias por conta e `prova_provisionamento_vultr.py` prova o provisionamento de ponta a ponta (#52).
- **Deploy — provisionamento comum**: módulo comum de provisionamento, comando `verificar` da Cloudflare e novas tentativas nas chamadas à Vultr (#57).
- **Deploy — origem por registro DNS**: o provisionamento aponta a origem por registro DNS, usa DCV por HTTP, imprime o plano antes de executar e desfaz até o Custom Hostname (#58).
- **Deploy — clone com deploy key**: o provisionamento clona o repositório com uma deploy key somente-leitura por instância, e as atualizações seguem por `git fetch`/`git checkout` de tag (#31).
- **Deploy — detector de firewall e certificado**: `deploy/verificar_firewall_servidores.py` confere por SSH, só leitura, se cada servidor aplica a lista de IPs da Cloudflare e serve o certificado do inventário (#71).
- **Certificados — inventário versionado**: inventário de certificados TLS e de origem no `qion-operacao` (#65), com verificação de hostname e de registro de origem, sem domínio fixo (#66); o verificador agendado do CI (#62) passa a rodar no `qion-operacao` (#67).
- **Publicação — snapshot público**: exportador de snapshot limpo com barreira de padrões privados, encoding UTF-8 nos scripts de deploy (#69) e modo `--verificar`, com regra de conformidade DP1 (origem só com Origin CA) e runbook de uptime (#70).
- **Documentação — implantação por cliente**: runbook e roteiros de importação do legado por cliente (#80), checklists de onboarding (#72, #73, #77, #78), GitHub do cliente, designer e Claude Design nas especificações e no playbook (#74, #75, #76).
- **Desenvolvimento — conformidade e governança**: camada de CI de conformidade (#29), regra DP2 de permissão de execução (#79), skill `qion-correcao-conformidade` e subagente de varredura (#27), índice de regras no `SessionStart` (#23, #24), pendências de memória por veracidade (#25), gate de testes por lote com `pytest-xdist` (#33), amarrador de conformidade (#32) e menor privilégio para agentes e workflows (#22).

### Corrigido

- **Deploy — backup**: `backup.sh` deixa de aninhar pastas numa 2ª execução no mesmo dia, o `rclone.conf` fica em `/etc/qion`, a chave do B2 é restrita e o cron dos clientes roda às 06:00 UTC (#81).
- **Deploy — cloud-init**: agenda a manutenção do SQLite, cria os logs do cron, gera o bundle ICP com `--url` e o download da cadeia ICP falha sem o hash SHA-512 publicado (#79).
- **Deploy — firewall de cliente**: firewall da instância e verificação de acesso externo (#60); Custom Hostname sem `custom_origin_sni` (#59).
- **Deploy — prova Vultr**: espera do SSH, diagnóstico do cloud-init e escolha automática de região e plano (#53); `needrestart`, marcador, plano de 2 GB primeiro e teto (#54); espera do lock do dpkg e leitura do SSH em UTF-8 (#55); confere a release como `qion` e grava o stderr (#56).
- **Certificados — robustez dos scripts**: ajustes de robustez nos scripts de certificados (#64).
- **Hooks — Stop**: reentrada do hook `Stop` e guarda de higiene de execução (#28).
- **Verificadores — frescor e validação de IP**: ajustes nos verificadores de conformidade, na validação de IP e no protocolo editorial (#50).
- **Deploy — textos e resíduos**: textos de governança, autoatendimento, deploy e preâmbulo canônico (#38).

### Alterado

- **Configuração — modelo único de `.env`**: um só modelo de `.env`, com a tabela completa de variáveis no manual (#48, #47); cofre de dev sincronizado, com rotina de frescor (#46).
- **Identidade — certificado A3**: a importação de certificado A3 deixa de aparecer na tela (#42).
- **Monitoramento — verificador de certificados**: o workflow do verificador deixa o repositório e passa a rodar no `qion-operacao`, com ajustes de texto (#67, #68).
- **Documentação — WhatsApp**: webhook obrigatório em produção e Webhook Secret igual ao App Secret; o túnel sai do parecer (#84).
- **Documentação — playbook de implantação**: nomes de clientes reais saem do playbook, por exigência da barreira de publicação (#86).
- **Documentação — release**: prompt e roteiro da release v1.54.0 (#85); sincronização local pós-merge (#39), criação da branch no Gate (#34), guardrails do protocolo de release (#35), fins de linha em disco (#37), lições do protocolo da v1.53.0 (#21), cruzamento do Cowork (#26), textos D1/D2 e verificadores (#30), decisão de substituir SumUp por Asaas (plano de ação, #51).
- **Hooks — Python do venv**: os hooks e o gate de commit passam a usar o Python do venv do projeto (#36).

### Removido

- **Desktop — instalador**: instalador desktop descontinuado, com `setup.iss`, `QiON.spec`, `build.ps1`, `launcher.py` e `wizard.py`, e a dependência `pystray` sai de `requirements.txt` (#40); resíduos do desktop e da decisão de `qion-releases` (#41); runtime desktop no ambiente de desenvolvimento, incluindo a rota `POST /encerrar` e a tela de servidor encerrado (#44).
- **Identidade — código A3 e `python-pkcs11`**: o código PKCS#11 sem uso e a dependência `python-pkcs11` saem do repositório e de `requirements.txt` (#43).
- **WhatsApp — túnel**: variáveis do túnel (`QUION_TUNNEL_ENABLED`, `QUION_CLOUDFLARED_SHA256`) saem do cofre de dev, do `.env` e do código (#45).
- **Configuração — `QUION_SYNC_MODE`**: a variável deixa de existir e a comparação de chaves do `preparar-nova-maquina` é corrigida (#49).

---

## [1.53.0] — 2026-09-21

### Adicionado

- **Financeiro — cobrança via WhatsApp (SumUp)**: o administrador cadastra as credenciais da SumUp em `/identity/configuracoes/pagamentos`; numa transação pendente, o perfil de gestão passa a poder emitir a cobrança, enviada ao paciente por WhatsApp como link de pagamento (`/pagamentos/r/{token}`). A confirmação chega por webhook da SumUp e dá baixa na transação. A tela da transação exibe o status do gateway e um botão para limpar a cobrança e reemitir. Nova finalidade de mensagem `envio_cobranca` (migrations 062–065). Requer `QUION_PAGAMENTOS_FERNET_KEY` (chave que cifra as credenciais) e `QUION_PUBLIC_BASE_URL`.
- **Identidade — código de verificação por WhatsApp**: a redefinição de senha (pelo administrador e pelo próprio usuário, em `/identity/recuperar-senha`) passa a enviar um código de 6 dígitos de uso único, com expiração e limite de tentativas; a senha só é alterada depois que o usuário confirma o código (migration 066).
- **Identidade — recuperação de senha por e-mail (Brevo)**: quando o WhatsApp não está disponível para códigos de verificação, o código é enviado por e-mail. O administrador configura as credenciais do Brevo em `/identity/configuracoes/email` (migration 067). Requer `QUION_EMAIL_FERNET_KEY`.
- **Implantação — autoatendimento web de migração**: novo fluxo em `/implantacao` para migrar dados de um sistema legado sem acesso ao servidor — envio do pacote em partes com extração segura, mapeamento visual de usuários legados, diagnóstico (dry-run), execução em segundo plano com painel de acompanhamento ao vivo e notificação por e-mail ao suporte. Durante a execução o sistema entra em modo de manutenção; pacotes temporários sem atividade há mais de 7 dias são removidos automaticamente (migration 068). Desligado por padrão: habilitar por instância com `QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA=true` (e-mail do suporte em `QUION_IMPLANTACAO_SUPORTE_EMAIL`).
- **Implantação — anexos de paciente**: a rotina de migração passa a importar anexos vinculados diretamente ao paciente (`paciente_anexos`).
- **Deploy — clientes em Vultr**: scripts `deploy/provisionar_cliente_vultr.py` e `deploy/atualizar_clientes_vultr.py` e runbook `docs/runbook_deploy_multicliente_vultr.md` para provisionar e atualizar clientes multicliente nessa nuvem.

### Corrigido

- **Identidade — convite por WhatsApp**: a mensagem de convite passa a incluir o botão com o link de aceite, que era omitido do envio à Meta.
- **Mensageria — lembretes de consulta**: o reforço diário que enfileira lembretes passa a usar a mesma regra de horário do lembrete criado com o agendamento (D-1; se cair em fim de semana ou feriado, o envio fica no próprio D-1, às 12:01).
- **Pessoas — navegação**: o link "Editar" na tela de detalhes preserva página, busca e itens por página da listagem de origem.
- **Documentos — verificação**: a mensagem de erro da página pública de verificação de documento passa a ser exibida com o estilo de alerta correto.
- **Implantação — pacote temporário**: a pasta temporária do pacote é removida ao fim de uma migração `--executar` bem-sucedida.

### Alterado

- **Identidade — senha temporária**: o administrador deixa de gerar senha temporária para um usuário; passa a enviar o código de verificação descrito acima.

---

## [1.52.2] — 2026-09-03

### Corrigido

- **POPs — navegação da impressão**: ao imprimir um POP e usar "Voltar"/"Cancelar", a lista volta a preservar a página, o filtro de busca, a categoria, o órgão regulador e os itens por página — antes retornava sempre à primeira página sem filtros.
- **Identidade — navegação de usuários**: ao abrir os detalhes de um usuário a partir de uma listagem paginada/filtrada e voltar, a lista passa a preservar página, busca e itens por página.
- **Documentos — armazenamento de PDFs**: os PDFs de impressão e assinados (ICP-Brasil) passam a ser gravados sob o diretório de dados (`QUION_DATA_DIR`), ao lado dos demais anexos, em vez de um diretório de instalação desconectado — assim são cobertos pelo backup diário e pelos runbooks de reset.
- **Deploy — backup diário**: `deploy/backup.sh` passa a copiar os três diretórios reais de arquivos vinculados a pessoas/pacientes (`anexos/`, `uploads_perfil/`, `documentos/`), substituindo a referência a um diretório (`/var/qion/files`) que a aplicação nunca utilizou.
- **Deploy — pipeline CI/CD**: o passo de verificação pós-restart passa a aguardar o serviço ficar pronto antes de checar a porta (elimina falso "failure" por corrida de inicialização) e a purga de cache da Cloudflare passa a rodar mesmo quando um passo anterior falha.

---

## [1.52.1] — 2026-08-30

### Adicionado

- **Deploy — pipeline CI/CD (GitHub Actions)**: a atualização de instâncias em produção (cliente clássico e multicliente) passa a poder ser executada por workflows do GitHub Actions (`deploy-classico.yml`, `deploy-multicliente.yml`), acionados manualmente via `gh workflow run`; a chave SSH e os tokens da Cloudflare passam a viver como *secrets* do repositório. Os procedimentos manuais de `rsync`/`ssh` seguem como referência canônica e caminho de fallback.

---

## [1.52.0] — 2026-08-30

### Adicionado

- **Mensagens de status (toasts)**: operações em Financeiro, POPs, Atendimento, Pacientes (responsáveis e anexos), Pessoas Jurídicas, opt-in e sincronização de templates do WhatsApp passam a exibir um aviso padronizado de sucesso, alerta ou erro — inclusive em ações que antes concluíam sem retorno visível. O aviso aparece independentemente do código HTTP da resposta.

### Corrigido

- **Formulários — mensagens de erro que não apareciam**: respostas de erro de validação (422) e de formulários HTML sem HTMX voltam a exibir a mensagem específica na própria tela ou modal, em vez de serem descartadas silenciosamente.
- **Filtros de período — data inválida**: uma data em formato inválido nos filtros de período (Agenda, Atendimento, Documentos, Financeiro, Auditoria de identidade, Mensageria e Perfil clínico do paciente) passa a ser ignorada com um aviso, em vez de gerar erro.
- **Acessibilidade — drawer do WhatsApp**: a largura e o `aria-valuenow` do controle de redimensionamento passam a ser aplicados via atributo de dados e inicialização por JS, corrigindo o estado inicial do handle.
- **Cache de CSS**: `dashboard.css` e `importacao.css` (carregados via `extra_head`) passam a ter versionamento anti-cache, evitando estilos desatualizados após uma atualização.

---

## [1.51.0] — 2026-08-24

### Adicionado

- **Campos de busca — botão de limpar embutido**: campos de busca por seleção única (autocomplete/busca-por-digitação) em Atendimento, Financeiro, Mensageria, Documentos, Pacientes, Identidade e POPs passam a exibir um botão "Limpar" embutido, dispensando apagar o texto manualmente.
- **Listas — contexto de retorno preservado em mais fluxos**: o retorno de criação/edição de categorias de POPs, modelos de Documentos, categorias e transações do Financeiro e da fila de Mensageria passa a preservar página, filtro de busca e itens por página.

### Corrigido

- **Financeiro/Atendimento/POPs/Identidade — campos de seleção convertidos para busca-por-digitação**: operadora (Atendimento e Financeiro), categoria financeira, categoria e órgão regulador de POPs, e filtro de usuário na auditoria deixam de usar `<select>`/TomSelect inertes (sem carregar opções) e passam a buscar por digitação.
- **Financeiro — forma de pagamento**: campo "Convênio", ausente no formulário de transações, foi adicionado; os 3 campos remanescentes de forma de pagamento tiveram o `data-tomselect` inerte removido.
- **Filtros — colisão de `name="q"` no `hx-include`**: corrigida em POPs e Financeiro/transações, onde múltiplos campos de busca-por-digitação com `name="q"` na mesma barra de filtros podiam enviar o valor errado ao backend.
- **Filtros — botão "Limpar"**: o hook `data-clear` deixa de ser bloqueado pela guarda "changed" do HTMX; adicionado botão "Limpar" em auditoria, log de auditoria e mensagens recebidas.
- **Listas — paginação ao trocar itens por página**: a página exibida passa a ser recalculada a partir do offset real (não da página derivada), corrigindo uma regressão em listas grandes; o tamanho de página passa a ser preservado ao filtrar/buscar em 29 listas do sistema.
- **Acessibilidade — rótulos e estilo inline**: `label`/`for` associados nos filtros de data; removido `style` inline dinâmico nos chips de status.
- **Compatibilidade Safari**: adicionado prefixo `-webkit-user-select` às 5 ocorrências restantes de `user-select: none` (galeria, dropzone de importação, chips, tabelas, drawer do WhatsApp).

---

## [1.50.0] — 2026-08-19

### Adicionado

- **Pacientes — anexos diretos**: pacientes passam a poder receber anexos vinculados diretamente ao cadastro (upload, download, pré-visualização, edição da data de aquisição e remoção), sem depender de um agendamento — nova tabela `paciente_anexos`.
- **Mensageria — drawer do WhatsApp redimensionável**: o painel flutuante de conversas ganha um handle para ajustar manualmente a largura, com a preferência persistida entre sessões.
- **Mensageria — chat mobile**: a tela de conversas do WhatsApp passa a navegar em tela cheia (lista/conversa), no padrão de aplicativos de mensagem, quando acessada pelo celular.
- **Documentos — cabeçalho/rodapé institucional**: cabeçalho, rodapé e envio por WhatsApp de documentos passam a usar sempre os dados do `administrador` ativo da instância, não os do profissional que gerou o documento; a alteração da fonte do cabeçalho passa a ser restrita ao papel `administrador`.

### Corrigido

- **Atendimento — cabeçalho de confirmação/lembrete**: mensagens de confirmação e lembrete de agendamento passam a usar os dados do `administrador` ativo da instância, não os do profissional individual.
- **Mensageria — painel flutuante do WhatsApp**: o modal "Nova mensagem"/seleção de pessoa e a preservação da posição de scroll do histórico passam a funcionar também dentro do painel flutuante, disponível em qualquer tela (antes só funcionavam na página cheia de `/mensageria/chat`).
- **Mensageria — busca de pessoa no modal "Nova mensagem"**: campo de busca deixa de herdar `hx-disabled-elt` indevidamente e volta a responder à digitação.
- **Pacientes — busca de responsável**: corrigida a mesma herança indevida de `hx-disabled-elt` no formulário de cadastro de responsáveis do paciente.
- **Mensageria — paginação do chat**: a quantidade de itens por página da lista de conversas passa a se manter estável durante as atualizações automáticas, com padrão ajustado para 10.
- **Mensageria — handle de redimensionamento do drawer**: passa a refletir corretamente a visibilidade do painel ao abrir/fechar.
- **Identidade — card "Alterar senha"**: centralizado com o mesmo container usado nas demais telas de autenticação.
- **Acessibilidade — rótulos sem `for`**: corrigidas as ocorrências reais em Pacientes, Atendimento, Documentos e Prontuários, incluindo o campo de profissional responsável no editor de Documentos.
- **Pacientes — anexos diretos**: a lista de anexos passa a aparecer corretamente já no carregamento inicial da página do paciente; a data de aquisição do anexo passa a vir preenchida com o dia atual por padrão.
- **Atendimento — exclusão de anexo**: ao excluir um anexo, o arquivo de prévia (`.webp`) correspondente também é removido, evitando arquivos órfãos.
- **Anexos — upload de `.dcm`/`.zip`**: passam a ser aceitos mesmo quando o navegador envia um `Content-Type` não confiável, usando a extensão do arquivo como fallback.
- **HTMX — mensagens de erro**: respostas de erro do backend passam a exibir a mensagem amigável específica, em vez de um toast genérico.
- **Anexos — banner de erro**: o banner de erro de upload/remoção é resetado corretamente após uma operação subsequente bem-sucedida.

---

## [1.49.1] — 2026-08-14

### Corrigido

- **Atendimento — calendário da agenda**: eventos da faixa antiga deixam de aparecer durante a navegação entre dias/semanas.
- **Atendimento — calendário no mobile**: a visão do calendário no celular passa a forçar sempre a exibição "dia" (`timeGridDay`), independentemente do estado anterior de navegação.
- **Identidade — formulário Alterar senha**: campos de senha passam a se empilhar em coluna única, com largura limitada, corrigindo o layout do formulário.
- **Identidade — card Convidar usuário**: campos e botão do formulário passam a se alinhar na mesma linha.
- **Compatibilidade Safari**: adicionado prefixo `-webkit-user-select` à utilitária `.user-select-none`, corrigindo a seleção de texto em navegadores baseados em WebKit.

---

## [1.49.0] — 2026-08-13

### Adicionado

- **POPs — página no índice do Caderno**: cada item do sumário do Caderno de POPs impresso passa a exibir o número real da página onde a seção começa, resolvido dinamicamente sem duplicar a geração do PDF.

### Corrigido

- **POPs — índice do Caderno**: corrigido o link do sumário que impedia o número de página de aparecer ao lado de cada item.
- **POPs — rodapé do Caderno**: corrigido o código do POP exibido no rodapé de algumas páginas, que vazava o código da seção anterior.
- **POPs — layout do índice do Caderno**: título e número de página de cada item do sumário passam a se alinhar em colunas.
- **PWA**: adicionado `apple-touch-icon` e ajustes de `theme-color`/estrutura para conformidade com auditoria de acessibilidade (`.hintrc`).

### Alterado

- **POPs — controle de acesso**: mutação (criar, editar, inativar/reativar, importar CSV, categorias) passa a ser restrita ao papel `administrador`; o papel `profissional` perde acesso a todo o módulo (listagem e impressão incluídas); o papel `colaborador` mantém apenas a impressão.
- **POPs — impressão pelo `colaborador`**: cabeçalho e rodapé do PDF impresso passam a usar sempre os dados do `administrador` ativo da instância, nunca os dados pessoais de quem imprimiu, por se tratar de documento institucional.

---

## [1.48.0] — 2026-08-13

### Adicionado

- **Listas — quantidade de itens por página configurável**: todas as listas gerenciáveis do sistema (pessoas, pessoas jurídicas, serviços, POPs, agendamentos, atendimento, calendário, prontuários, documentos, financeiro, identidade/usuários, mensageria) ganham um seletor "Itens por página" (opções 5/10/20/40/80/160/320, padrão mantido em 5) que recarrega a lista via HTMX sem perder filtros ou posição de âncora.

---

## [1.47.1] — 2026-08-10

### Corrigido

- **Documentos — verificação de autenticidade**: o hash de assinatura só é aceito como prova de autenticidade (verificação, download ICP, validação por QR) depois de o documento ser efetivamente assinado digitalmente; documentos apenas finalizados deixam de passar por essa checagem indevidamente.
- **Documentos — assinatura ICP-Brasil**: a assinatura digital passa a gerar o PDF a partir de uma origem independente da impressão, garantindo que os arquivos de impressão e de assinatura ICP nunca se sobreponham.
- **Documentos — impressão**: o PDF de impressão deixa de exibir QR Code e código de validação digital quando o documento nunca foi assinado digitalmente.
- **Pacientes — vínculo a pessoa existente**: corrigido bloqueio silencioso do formulário ao vincular paciente a uma pessoa já cadastrada — campos ocultos (nome completo, data de nascimento, sexo) não exigem mais preenchimento quando a seção está oculta.
- **Documentos — editor**: o autocomplete "Carregar modelo" deixa de retornar 403 para profissionais.
- **Prontuários — editor**: o autocomplete "Inserir modelo" deixa de retornar 403 para profissionais.

---

## [1.47.0] — 2026-08-08

### Adicionado

- **Profissional/Identity/Pessoas Jurídicas — rotas autenticadas de entrega de assinatura e logomarca**: imagem de assinatura (rubrica) do profissional e logomarca (pessoa física e jurídica) passam a ser servidas por rotas `GET` dedicadas e autenticadas (`/profissional/assinatura/{arquivo}`, `/identity/configuracoes/perfil/logomarca/{arquivo}`, `/pessoas-juridicas/{pj_id}/logomarca/{arquivo}`), com checagem de posse — retornam 404 quando o arquivo não pertence ao usuário autenticado.

### Corrigido

- **Profissional/Identity/Pessoas Jurídicas — erro 500 ao enviar imagem de assinatura ou logomarca em produção**: os três uploads gravavam o arquivo em `app/static/uploads/`, fora do diretório de dados (`QUION_DATA_DIR`) e dentro da árvore de código sincronizada a cada deploy — em produção, o processo do serviço (usuário não privilegiado) não tinha garantia de permissão de escrita ali após o primeiro deploy, e o arquivo, quando gravado, ficava exposto publicamente pelo nginx sem controle de acesso. Armazenamento passa a usar `pasta_quion()`, mesmo padrão já validado para as imagens do editor de texto.
- **Erros internos (500) não tratados deixavam de ser registrados em log**: o handler genérico de exceções agora grava o traceback antes de responder o JSON de erro genérico, permitindo diagnosticar falhas futuras a partir do log do servidor.

---

## [1.46.5] — 2026-08-07

### Corrigido

- **Mensageria — duplo envio ao trocar finalidade do template rapidamente**: o `<select>` de finalidade na lista de templates WhatsApp (`/mensageria/templates/`) não desabilitava durante a requisição HTMX, permitindo que trocas rápidas de seleção disparassem requisições concorrentes; agora desabilita durante o envio, mesma proteção já aplicada a botões e formulários (v1.46.4).

---

## [1.46.4] — 2026-08-07

### Corrigido

- **Formulários e listas — proteção contra duplo envio (duplo clique)**: botões e formulários com envio via HTMX (toggles de listagem, formulários de cadastro/modal, sincronização de templates WhatsApp, upload de anexos) agora desabilitam o elemento de disparo durante a requisição, prevenindo envios duplicados por clique repetido ou lentidão de rede.

---

## [1.46.3] — 2026-08-07

### Corrigido

- **Documentos — `_format` do protocolo ITI não reconhecido por causa de `+` não escapado**: mesmo com CORS corrigido (v1.46.2), o método "Ler QR Code" continuava devolvendo o PDF em vez do JSON esperado pelo VALIDAR. Causa confirmada via HAR real: o VALIDAR envia `_format=application/validador-iti+json` sem fazer percent-encoding do `+`, que é decodificado como espaço pela convenção `application/x-www-form-urlencoded` — a comparação exata do parâmetro falhava silenciosamente e a rota caía no branch de fallback (PDF binário) em vez do branch do protocolo ITI (JSON). A comparação agora normaliza espaço de volta para `+` antes de comparar, tolerando tanto a forma crua quanto a devidamente escapada (`%2B`).

---

## [1.46.2] — 2026-08-07

### Corrigido

- **Documentos — leitura do QR Code de validação ITI bloqueada por CORS**: mesmo após a URL "nua" (v1.46.1), o método "Ler QR Code" no `validar.iti.gov.br` continuava falhando com o aviso "Utilize um QR Code compatível". Causa: o leitor de QR Code do VALIDAR roda como JavaScript no navegador do usuário e faz uma requisição `fetch` cross-origin contra a rota `/documentos/{id}/validar-qr/{hash}` — sem o cabeçalho `Access-Control-Allow-Origin`, o navegador bloqueia a leitura da resposta mesmo quando o backend responde corretamente. Adicionado `CORSMiddleware` restrito aos três domínios oficiais do ITI (produção, homologação e teste), sem exposição de cookies de sessão (`allow_credentials=False`); nenhuma outra rota muda de comportamento.

---

## [1.46.1] — 2026-08-06

### Corrigido

- **Documentos — QR Code de validação ITI não lido pelo VALIDAR**: o cliente de leitura de QR Code do `validar.iti.gov.br` falhava com erro genérico de QR Code incompatível ao ler o segundo QR Code impresso no PDF assinado. Causa: a URL gravada continha `?hash=...`, e o guia do desenvolvedor do ITI exige uma URL "nua" (sem parâmetros prévios) para acrescentar `_format`/`_secretCode` sem ambiguidade. A rota `GET /documentos/{id}/validar-qr` passa a receber o hash como segmento de path (`/validar-qr/{hash}`) em vez de query string; `/verificar`, `/baixar-icp` e `/download-icp` não foram alterados.

---

## [1.46.0] — 2026-08-06

### Adicionado

- **Documentos — validação oficial VALIDAR/ITI**: nova rota `GET /documentos/{id}/validar-qr` implementa o protocolo do VALIDAR (Instituto Nacional de Tecnologia da Informação, Capítulo IV do guia do desenvolvedor) — suporta os três métodos de validação: "Colar URL" (aponta para `/baixar-icp`), "Ler QR Code" (novo QR Code impresso no PDF com código dedicado) e `_format=application/validador-iti+json`, que devolve o JSON `signatureFiles`. Novo campo `codigo_verificacao_qr` (8 caracteres) é gerado junto do `hash_assinatura` na finalização do documento e zerado ao limpar/cancelar a assinatura. O PDF assinado passa a imprimir, além do QR/link já existente de `/verificar`, uma URL em texto simples e um segundo QR Code dedicados à validação oficial.

### Alterado

- **Financeiro — navegação de Categorias unificada no Painel**: a entrada "Categorias" sai do menu CADASTROS e passa a ser acessada por um botão no Painel Financeiro; os botões "← Voltar" de Transações, Lote de Convênio e Comissões (acessadas diretamente pelo menu) são renomeados para "Painel".

---

## [1.45.1] — 2026-08-06

### Corrigido

- **Documentos — botões de ação sem checagem de posse**: Editar, Finalizar, Reabrir e Assinar com ICP-Brasil apareciam para qualquer usuário autenticado, independentemente de ser o dono do registro; Cancelar e Remover agora aceitam exceção para administrador (não colaborador), e a tela de finalização (`GET /{id}/finalizar`) deixa de recusar acesso ao administrador. Quando nenhuma ação de mutação está disponível, a lista oferece "Ver" em vez de célula vazia.
- **Atendimento — reenvio manual de WhatsApp reportava sucesso sem template aprovado**: o reenvio manual de confirmação/lembrete retornava sucesso ao usuário mesmo quando nenhum template `APPROVED` estava vinculado à finalidade; agora retorna 422. Os botões "Reenviar confirmação"/"Reenviar lembrete" só aparecem quando o template correspondente existe; caso contrário, um aviso explica a ausência.
- **Documentos — botão "Enviar via WhatsApp" sem template aprovado**: o botão era exibido incondicionalmente para documentos finalizados/assinados, abrindo o modal mesmo sem template `APPROVED` vinculado ao envio; agora só aparece quando há ao menos um template aprovado, com aviso explicando a ausência caso contrário.

---

## [1.45.0] — 2026-08-05

### Adicionado

- **Documentos — acesso público à verificação de autenticidade**: `/documentos/{id}/verificar` e `/documentos/{id}/baixar-icp` passam a aceitar requisições sem sessão, desde que o parâmetro `hash` corresponda exatamente ao hash de assinatura do documento (`secrets.compare_digest`) — a pessoa que assinou digitalmente um documento (paciente/cliente) não tem e não deve ter conta de usuário no QiON, e antes só conseguia validar/baixar o próprio PDF se estivesse logada. Sem sessão de dono/gestor **e** sem hash correto, a resposta é **404** idêntica ao caso de documento inexistente — nenhuma informação (título, nome de paciente) é exposta pela mera tentativa de acesso, evitando enumeração de IDs. Nova dependência `get_current_user_opcional` (`app/dependencies.py`) para rotas com esse mecanismo alternativo de autorização.
- **Documentos — tela de verificação como página pública standalone**: `verificar.html` deixa de estender o layout autenticado (sidebar) — passa a ser uma página própria, no mesmo padrão estrutural das páginas `identity/` (favicon, folhas de estilo com cache-busting). O link "← Voltar" só aparece para sessão autorizada; o botão "Baixar PDF assinado" propaga o hash para funcionar também no acesso anônimo. O botão "Verificar" em `visualizar.html` agora abre em nova aba.
- **Identity — URL pública efetiva em Configurações**: `/identity/configuracoes` exibe o domínio configurado em `QUION_PUBLIC_BASE_URL`, ou um aviso explícito de que o QR/link de documentos está usando o endereço interno — permite confirmar a configuração ativa sem acesso ao `.env` do servidor.

### Corrigido

- **Documentos — observabilidade de `QUION_PUBLIC_BASE_URL`**: a geração do PDF agora registra em log (INFO) o `base_url` efetivamente usado no QR/link de verificação e sua origem (variável configurada ou fallback para o bind interno) — como o QiON não recarrega configuração em tempo de execução, essa é a forma de confirmar, sem adivinhação, se um reinício pendente após editar o `.env` já foi aplicado. `docs/runbook_deploy_producao_beta.md` e `docs/runbook_deploy_multicliente.md` agora alertam que alterar essa variável exige reiniciar o processo.

---

## [1.44.3] — 2026-08-05

### Corrigido

- **Documentos — botão "Verificar" sem código de integridade**: o botão "Verificar" na tela de detalhe do documento (`visualizar.html`) apontava para `/documentos/{id}/verificar` sem a query string `?hash=`, fazendo a tela exibir "Nenhum código de integridade fornecido para verificação" mesmo em produção com `QUION_PUBLIC_BASE_URL` já configurado — o QR/link do PDF impresso já incluía o hash corretamente desde a correção anterior, mas esse segundo ponto (link interno do próprio QiON) não havia sido corrigido. O `href` agora inclui `?hash={{ documento.hash_assinatura }}` quando disponível.

---

## [1.44.2] — 2026-08-05

### Corrigido

- **ICP-Brasil — "Signatário: Desconhecido" na tela `/documentos/{id}/verificar`**: `ler_info_assinatura_icp` lia `cert.subject` com a API de `cryptography.x509.Certificate` (`get_attributes_for_oid`), mas `sig.signer_cert` do pyHanko é `asn1crypto.x509.Certificate` — tipo sem esse método. A chamada lançava `AttributeError` sempre, capturado silenciosamente e caindo no fallback `"Desconhecido"` para qualquer certificado A1/A3, em qualquer ambiente. Corrigido para ler via `cert.subject.native.get("common_name")`, com fallback para `.human_friendly`. O mock de teste (`_make_mock_sig`) construía o certificado com o tipo errado (`cryptography.x509`) e por isso não pegava a regressão; agora usa `asn1crypto.x509.Certificate.load()` sobre o DER, fiel ao tipo real devolvido pelo pyHanko.
- **ICP-Brasil — QR Code/link de verificação aponta para endereço interno em produção**: o QR Code e o link impressos no rodapé do PDF assinado usavam sempre `http://{QUION_HOST}:{QUION_PORT}` (o bind do Uvicorn) — em VPS (`app.qion.site`, atrás de nginx) isso gera um link inacessível de fora do servidor, fazendo a tela de verificação exibir "Nenhum código de integridade fornecido" mesmo a partir do QR Code do próprio PDF. Nova variável `QUION_PUBLIC_BASE_URL` (vazia por padrão, preservando o comportamento desktop) permite configurar o domínio público; documentada em `.env.example`, `.env.template` e nos manuais `runbook_deploy_producao_beta.md`/`runbook_deploy_multicliente.md`. No deploy multi-cliente, o novo placeholder `__DOMINIO_PUBLICO__` propaga automaticamente o `--dominio` de cada cliente para essa variável.

### Adicionado

- **Documentos — botão "Baixar PDF assinado" na tela de verificação**: a tela `/documentos/{id}/verificar` não oferecia nenhuma forma de baixar o PDF assinado ICP-Brasil — o único link existente (`/download-icp`) abre o arquivo inline em nova aba por design (comportamento preservado, usado em outros 3 pontos da UI). Nova rota `/{documento_id}/baixar-icp`, seguindo o padrão de `baixar_anexo` (`Content-Disposition: attachment`), exposta como botão visível apenas quando há assinatura ICP.

---

## [1.44.1] — 2026-08-05

### Corrigido

- **Prontuários — "Agendamento não encontrado" ao abrir Ficha de Evolução como administrador/colaborador**: `GET /prontuarios/novo/{id}` usava um helper (`_ctx_agendamento`) que colapsava "agendamento inexistente" e "agendamento de outro profissional" em um único 404, e tanto o gateway `GET /prontuarios/agendamento/{id}` quanto o botão "+ Novo" redirecionavam/apontavam para essa rota sem checar posse — um administrador/colaborador visualizando o agendamento de outro profissional (sem fichas ainda) caía num beco sem saída rotulado incorretamente como "não encontrado". A rota de criação agora distingue 404 (não existe) de 403 (existe, mas pertence a outro profissional); o gateway só redireciona automaticamente para a criação quando o usuário autenticado é o dono; o botão "+ Novo" só aparece para o profissional dono. Nova regra de conformidade §4.7 (`docs/especificacao_crud_lista_gerenciavel.md`) previne a recorrência em outras rotas restritas por posse.

---

## [1.44.0] — 2026-08-05

### Adicionado

- **Nginx — HSTS na origem**: os dois fluxos de deploy (clássico e multicliente) passam a enviar `Strict-Transport-Security` (180 dias, `includeSubDomains`, sem `preload`) no bloco `:443`; nenhuma camada enviava esse cabeçalho até então — o "Always Use HTTPS" da Cloudflare só redireciona na borda, sem efeito em conexões subsequentes.

### Corrigido

- **Nginx — IP real do cliente restaurado via Cloudflare**: os dois fluxos de deploy passam a confiar em `CF-Connecting-IP` (`set_real_ip_from`/`real_ip_header`/`real_ip_recursive`) para faixas oficiais da Cloudflare; antes, `$remote_addr` era sempre um IP de borda da Cloudflare, o que chegava incorreto na trilha de auditoria da aplicação.

---

## [1.43.1] — 2026-08-04

### Corrigido

- **Auth — cache-busting ausente nas páginas standalone (causa raiz do logo com tamanho errado em produção)**: `login`, `setup`, `aceitar_convite`, `recuperar_senha`, `redefinir_senha` e `servidor_encerrado` carregavam `auth.css` e demais estáticos sem `?v={{ _sv }}`; navegadores com cache de longa duração (nginx em produção) continuavam servindo uma cópia de `auth.css` anterior à regra `.auth-logo-img`, fazendo o logo renderizar em resolução nativa (3856×1333px) e cobrir a tela. As 6 páginas passam a usar `?v={{ _sv }}` em todos os links/scripts estáticos, e o `<img class="auth-logo-img">` ganha `width="116" height="40"` como salvaguarda contra CSS desatualizado ou atrasado. Nova regra de conformidade H10 previne a recorrência.

---

## [1.43.0] — 2026-08-04

### Adicionado

- **Identidade visual — nova marca oficial do QiON**: biblioteca de assets de marca (ícone, ícone+wordmark, ícone+wordmark+tagline, em ciano/branca/preta) em `app/static/img/marca/`, com especificação de uso em `docs/prompt_identidade_visual_qion.md`. O logo da sidebar/topbar passa de texto estilizado para a imagem oficial da marca; favicon, ícones PWA (192/512) e instalador desktop (`.ico`) agora são gerados a partir da nova master.

### Corrigido

- **Auth — favicon ausente em páginas standalone**: `login`, `recuperar_senha`, `redefinir_senha`, `servidor_encerrado` e o fallback offline da PWA (`offline.html`) não exibiam favicon na aba do navegador; nova regra de conformidade H9 previne a recorrência.

---

## [1.42.2] — 2026-08-04

### Corrigido

- **WhatsApp — acesso às credenciais some depois da primeira configuração**: o botão "Configurar credenciais" em `/whatsapp` só era exibido enquanto o módulo estava inativo; assim que configurado, nenhum elemento do sistema levava mais até `/identity/configuracoes/whatsapp`. Agora o link é sempre visível, alternando rótulo/variante ("Configurar credenciais" quando inativo, "Editar credenciais" quando ativo).

---

## [1.42.1] — 2026-08-04

### Alterado

- **Base — ordem dos botões do rodapé do sidebar**: o botão "WhatsApp" passa a aparecer antes de "Fechar servidor" no rodapé do menu lateral.

---

## [1.42.0] — 2026-08-04

### Adicionado

- **Painel flutuante de mensagens — paginação compacta da lista de conversas**: nova paginação dedicada (anterior/próxima + "página X de Y") para a coluna de 320px de contatos, no lugar do componente genérico de tabela, que quebrava e cortava texto nessa largura.
- **Painel flutuante de mensagens — botão dedicado de "Nova mensagem"**: dentro de uma conversa com a janela de atendimento de 24h fechada, o antigo link de texto embutido no aviso dá lugar a um botão de primeira classe com ícone de escrever.

### Alterado

- **Painel flutuante de mensagens — "Minimizar" no lugar de "← Voltar"**: o botão no cabeçalho da tela cheia `/mensageria/chat` agora minimiza de volta para o painel flutuante (mantendo o contexto de onde o usuário veio, ou `/atendimento` como destino padrão), em vez de navegar para uma tela fixa sem relação com o conceito de painel.
- **Mensageria — chat não pré-seleciona mais conversa ao abrir**: `/mensageria/chat` e o painel flutuante abrem sempre no estado "Selecione uma conversa...", mesmo havendo conversas — decisão de UX revertida (evitar abrir direto numa conversa não escolhida pelo usuário).
- **Configurações — remove card redundante de "Mensageria"**: o acesso à mensageria já é oferecido pelo item "Mensagens" do menu lateral e pelo botão do rodapé do sidebar; o card em Configurações duplicava esse ponto de entrada.
- **Mensageria — link da fila técnica renomeado**: dentro do chat, o link para `/mensageria/fila` volta a se chamar "Fila técnica" (antes usava "Mensageria", texto ambíguo com o card removido de Configurações).

---

## [1.41.0] — 2026-08-03

### Adicionado

- **Painel flutuante de mensagens — overlay, clique-fora e Esc**: o painel flutuante do WhatsApp (`#global-drawer`) passa a ter um overlay semitransparente atrás dele quando aberto; clicar fora do painel ou pressionar Esc fecha o painel. Antes, o conteúdo por trás ficava totalmente clicável com o painel aberto.
- **Painel flutuante de mensagens — item de conversa acessível por teclado**: item de conversa na lista de contatos agora é alcançável via Tab e ativável via Enter/Espaço, com foco visível, tanto no painel flutuante quanto na página cheia `/mensageria/chat`.
- **Painel flutuante de mensagens — indicador de carregamento na busca**: campo de busca de conversas mostra indicador de carregamento durante a busca, no mesmo padrão já usado em Agendamentos/Calendário.

### Corrigido

- **Mensageria — badge de status sem cor no chat**: badge de status de mensagem ("Falhou", "Enviado" etc.) não tinha cor de fundo/texto no chat (página cheia e painel flutuante) porque as classes `.status-*` não eram carregadas nessas telas; agora `mensageria.css` é global.
- **Mensageria — bolha de mensagem falhada sem diferenciação visual**: mensagem enviada com `status='falhou'` agora tem estilo próprio na bolha, além do badge.
- **Painel flutuante de mensagens — raio de canto e tooltip**: painel ganhou raio de canto visível no lado esquerdo; botão "fechar" do painel ganhou tooltip nativo (`title`), igual ao botão "tela cheia".
- **Painel flutuante de mensagens — rodapé fechado**: removida repetição de texto entre o placeholder do campo desabilitado e o aviso de janela de 24h; textarea desabilitado ganhou indicação visual explícita.

---

## [1.40.0] — 2026-07-29

### Adicionado

- **Mensageria — interface de chat estilo WhatsApp Web**: nova rota `/mensageria/chat` com layout de duas colunas (contatos + conversa), agrupando o histórico de mensagens enviadas e recebidas por pessoa (ou por número, quando desconhecida). Responder dentro da janela de atendimento de 24 h da Meta envia como `mensagem_resposta`; fora da janela, o rodapé fica desabilitado com um atalho para o modal "Nova mensagem" (`mensagem_livre`). Lista de contatos e conversa aberta se atualizam automaticamente a cada 30 s.
- **Mensageria — painel flutuante do WhatsApp**: um atalho no rodapé do menu lateral (acima de "Encerrar", visível para administrador/colaborador) abre a mesma interface de chat como um painel deslizante sobreposto, sem sair da tela atual. O estado aberto/fechado persiste entre navegações.
- **Mensageria — hard-block síncrono de opt-in em `mensagem_livre`**: o envio de mensagem livre (tanto pelo chat quanto pelo formulário existente `/mensageria/fila/nova`) passa a verificar o consentimento (opt-in) da pessoa antes de enfileirar, bloqueando com mensagem clara quando ausente. Antes, a única verificação ocorria minutos depois no worker assíncrono, cancelando a mensagem em silêncio.

### Alterado

- **Menu e configurações — acesso à mensageria**: o item "Mensagens" do menu lateral e o card correspondente em Configurações passam a apontar para a nova interface de chat (`/mensageria/chat`); a lista técnica da fila continua acessível via "Fila técnica"/"Chat" nas duas direções.

---

## [1.39.0] — 2026-07-29

### Adicionado

- **Identidade — envio de nova senha via WhatsApp**: o modal "Credenciais geradas" (ação "Gerar nova senha" no detalhe do usuário) ganha um botão "Enviar via WhatsApp" que enfileira a mensagem para envio imediato pelo template Meta aprovado vinculado à finalidade "Envio de Nova Senha". O botão só aparece quando há template aprovado e a pessoa do usuário tem telefone válido cadastrado; a cópia manual ("Copiar") continua disponível e inalterada.

### Alterado

- **Identidade — geração de nova senha deixa de enviar WhatsApp automaticamente**: "Gerar nova senha" enviava a mensagem de forma automática e silenciosa (sem feedback de sucesso/erro) sempre que o usuário-alvo já tinha telefone e template aprovado. O envio passa a ser sempre uma ação explícita do administrador via botão, evitando duplicidade e dando visibilidade ao resultado.

---

## [1.38.0] — 2026-07-29

### Adicionado

- **Identidade — envio de convite de usuário via WhatsApp**: a tela de Convites (`/identity/usuarios/convites`) ganha um campo "Telefone" (opcional) no formulário e, na listagem de convites pendentes, um botão "Enviar via WhatsApp" que enfileira o convite para envio imediato pelo template Meta aprovado vinculado à finalidade "Envio de Convite para Usuário". O botão só aparece quando há template aprovado vinculado e o convite tem telefone válido cadastrado; a cópia manual da mensagem de convite continua disponível e inalterada.

---

## [1.37.2] — 2026-07-29

### Corrigido

- **Atendimento — feedback de reenvio de mensagem WhatsApp ficava preso na tela**: o aviso "Mensagem enfileirada com sucesso." (ou de erro) do reenvio de confirmação/lembrete não desaparecia sozinho, exigindo recarregar a página; e um segundo clique logo em seguida não produzia nenhuma mudança visível quando o texto era idêntico ao anterior. Passa a usar o toast padrão do sistema, que some sozinho em ~5s e sempre aparece como um novo aviso a cada clique.

---

## [1.37.1] — 2026-07-28

### Corrigido

- **Mensageria — erro ao vincular finalidade a template ficava invisível (422 mudo)**: quando o template não atendia ao contrato de variáveis da finalidade (caso comum com os templates de demonstração da Meta), o formulário não gravava e não mostrava nada — o HTMX descarta respostas 4xx por padrão. O erro passa a aparecer como alerta na tela, com o nome do template, a contagem de variáveis encontrada/exigida e a lista ordenada do que preencher; o select volta ao valor realmente salvo no banco. Um alerta de erro anterior some assim que uma vinculação é bem-sucedida.

### Alterado

- **Mensageria — tabela de templates mostra a contagem de variáveis**: nova coluna "Variáveis"; o select de finalidade passa a desabilitar, com explicação no rótulo, as opções incompatíveis com o template — evita a tentativa de vinculação inválida em vez de só explicar depois.

---

## [1.37.0] — 2026-07-28

### Adicionado

- **Mensageria — catálogo de finalidades WhatsApp**: as finalidades de mensagem passam de 3 para 9 (confirmação de agendamento, lembrete de atendimento, envio de documento com/sem aceite, resposta na janela de 24h da Meta, mensagem com texto livre, nova senha, convite, recuperação de senha), com labels canônicos em todas as telas e vinculação de template validada contra o contrato de variáveis de cada finalidade.
- **Mensageria — aceite de documento via WhatsApp**: templates com finalidade "Envio de Documento com Aceite" registram o clique em "Concordar" como aceite imutável e auditável, exibido como selo no detalhe do documento.
- **Atendimento — confirmação de presença via WhatsApp**: o clique em "Confirmar Presença" no lembrete de atendimento muda o status do agendamento para confirmado automaticamente, com auditoria; cliques após o horário do atendimento são registrados e ignorados.

### Corrigido

- **Mensageria — confirmação e lembrete de agendamento enviados sem variáveis**: a mensagem era enfileirada sem preencher nenhuma variável do template, fazendo o envio falhar ou chegar incompleto; agora preenche nome do paciente, data/hora, profissional e endereço da clínica.
- **Mensageria — recuperação de senha não era entregue fora da janela de 24h**: "esqueci minha senha" enviava texto livre, que a Meta só entrega dentro da janela de atendimento de 24h; passa a usar template aprovado quando configurado, com o texto livre como reserva.
- **Atendimento — lembrete em fim de semana ou feriado chegava com até ~68h de antecedência**: quando o D-1 do lembrete caía em dia não útil, o sistema recuava até o dia útil anterior; agora envia no próprio D-1 às 12:01.
- **Mensageria — vinculação de finalidade a template travava silenciosamente em caso de conflito**: o HTMX descartava a resposta de erro 409, deixando o formulário sem feedback; agora mostra um alerta e mantém o select sincronizado com o banco.

### Alterado

- **Mensageria — Nova Mensagem sem seleção manual de transporte**: o formulário deixa de expor "Tipo: Texto/Template"; a finalidade é fixa por contexto (mensagem livre ou resposta dentro da janela de 24h) e o transporte é derivado automaticamente.
- **Atendimento — reenvio manual de confirmação e lembrete unificado**: ambos passam a ficar disponíveis apenas até 1 hora antes do início do atendimento — antes, cada um seguia uma regra diferente.
- **Documentos — modal "Enviar via WhatsApp" passa a escolher finalidade, não template**: em vez de listar todos os templates aprovados, oferece só as finalidades de documento já configuradas.

---

## [1.36.0] — 2026-07-24

### Adicionado

- **Editor de texto rico — inserção de imagens**: os editores de texto rico (Prontuários, Modelos de Evolução, Modelos de POPs, Documentos e Modelos de Documentos) passam a aceitar imagens por colar (Ctrl+V), arrastar ou botão da barra de ferramentas; a imagem é enviada ao servidor, convertida para WebP e referenciada por URL interna autenticada, com renderização fiel também no PDF gerado.
- **Financeiro — importação de categorias por CSV**: nova rotina de importação de categorias financeiras via CSV, com botão "Importar CSV" na listagem.
- **POPs — importação de categorias e modelos por CSV**: nova rotina de importação de categorias de POPs e de modelos de POPs via CSV, com botão "Importar CSV" nas duas listagens.
- **Implantação — pacote de migração ampliado**: o pacote de migração de dados legados passa a incluir operadoras e a vincular a operadora de cada agendamento importado; agendamentos futuros importados com status "agendado" passam a enfileirar mensagens de confirmação/lembrete automaticamente, com opt-in registrado para o paciente quando há telefone válido.

### Alterado

- **Editor de texto rico — biblioteca Quill local**: a biblioteca do editor de texto rico (Quill) deixa de ser carregada de um serviço externo (CDN) e passa a ser servida pelo próprio QiON, permitindo edição de texto em instalações desktop sem internet.

---

## [1.35.0] — 2026-07-24

### Adicionado

- **POPs — módulo de impressão de Procedimentos Operacionais Padrão**: nova área "POPs" no menu para cadastrar, catalogar e imprimir POPs padronizados (exigências de ANVISA e Conselhos de Classe), com categorias, modelos com editor de texto rico, cabeçalho PJ/PF automático e PDF gerado sob demanda sem persistir arquivo em disco.

### Corrigido

- **Infraestrutura — nginx recusava aplicar configuração em produção**: a diretiva `gzip on` duplicada entre a configuração padrão do Ubuntu e `nginx-http.conf` fazia `nginx -t` falhar ao atualizar o cliente Clássico; removida a duplicidade.

### Alterado

- **Menu lateral — grupo Modelos**: o item POPs fica visível para todos os papéis; Modelos de Evolução e Modelos de Documentos continuam restritos a administrador/colaborador.

---

## [1.34.0] — 2026-07-24

### Adicionado

- **Infraestrutura — backup externo**: o backup diário do banco passa a ter verificação de integridade automática e, quando configurado, envio para armazenamento externo (Backblaze B2); antes ficava só no próprio servidor, sem checagem.
- **Infraestrutura — proteção Cloudflare**: limite de tentativas de login por IP e proteção contra bots (Bot Fight Mode) ativados na borda.

### Corrigido

- **Desempenho — geração de PDF e assinatura digital travava o sistema para todos**: gerar o PDF de um documento ou assinar digitalmente (ICP-Brasil) congelava a aplicação inteira até terminar, impedindo qualquer outro usuário de navegar ou fazer login nesse intervalo; agora roda em segundo plano sem bloquear os demais.
- **Desempenho — login e troca de senha travavam o sistema para todos**: mesmo problema de congelamento durante a verificação de senha; corrigido.

### Alterado

- **Infraestrutura — arquivos estáticos**: passam a ser servidos diretamente pelo servidor web (nginx) em vez de pela aplicação, com cache de longa duração — telas carregam mais rápido.

---

## [1.33.0] — 2026-07-23

### Adicionado

- **Autenticação — uso em celular**: Login, Recuperar Senha, Redefinir Senha e Aceitar Convite passam a ser utilizáveis em telas de até 768px, sem estouro horizontal e sem o zoom automático do iOS Safari ao focar campos; preenchimento automático de usuário/senha habilitado nos navegadores.
- **Navegação — menu lateral em celular**: em telas de até 768px, o menu lateral vira um painel deslizante aberto por um botão no topo, fechado por padrão; telas ainda não adaptadas para celular passam a exibir um aviso dispensável (nunca bloqueiam o uso). Acima de 768px nada muda.
- **Atendimento — Agenda em celular**: em telas de até 768px, a Agenda abre por padrão na visão do dia atual com navegação entre dias; mini-calendário e legenda (antes ocultos nesse tamanho de tela) passam a aparecer em blocos abaixo do calendário, com toque no mini-calendário navegando e rolando a página até ele; a área do calendário ocupa a altura necessária para mostrar o expediente completo, em vez de truncar em poucas horas; arrastar/redimensionar agendamentos por toque fica desabilitado, mantendo criação e remarcação pelos formulários.

### Corrigido

- **Atendimento — CSS da Agenda sem controle de versão**: o link da folha de estilos da Agenda não tinha parâmetro de versão, podendo fazer o navegador manter um layout desatualizado em cache após uma atualização do sistema; corrigido.

### Alterado

- **Atendimento — biblioteca de calendário local**: a biblioteca de calendário (FullCalendar) deixa de ser carregada de um serviço externo (CDN) e passa a ser servida pelo próprio QiON.

---

## [1.32.2] — 2026-07-23

### Corrigido

- **Pacientes — desativar/reativar e responsáveis sem checagem de permissão**: desativar/reativar cadastro de paciente e gerenciar responsáveis (adicionar, definir principal, remover) eram acessíveis a qualquer usuário autenticado, sem checagem de papel ou vínculo com o paciente; agora restrito a administrador/colaborador, ou a profissional com agendamento próprio com o paciente.
- **Recuperação de senha — senha temporária exposta na tela**: a senha temporária era sempre exibida em texto puro na página de recuperação de senha, mesmo quando o envio por WhatsApp foi concluído com sucesso, permitindo a qualquer pessoa com o e-mail da vítima obter acesso à conta; agora só é exibida na tela quando não há telefone cadastrado para o envio.
- **WhatsApp — webhook aceitava requisições não assinadas**: sem um segredo de assinatura configurado, o endpoint público de webhook aceitava qualquer requisição sem validação de origem; agora rejeita por padrão fora do ambiente de testes.
- **WhatsApp — payload malformado no webhook**: um payload com formato inesperado podia derrubar o processamento do webhook com erro não tratado; agora itens malformados são ignorados individualmente.
- **WhatsApp — janela de duplicidade de envio em caso de queda do servidor**: uma interrupção do processo entre o envio bem-sucedido pela API da Meta e a gravação do status podia levar a reenviar a mesma mensagem ao paciente no próximo início do servidor; janela de exposição reduzida.
- **Financeiro — condição de corrida na baixa e na edição de lançamentos**: duplo clique ou nova tentativa sobre a mesma baixa podia gerar uma segunda despesa de comissão para o mesmo recebimento; edição concorrente com uma baixa podia alterar valor/categoria de um lançamento que acabara de ser marcado como pago. Ambos corrigidos.
- **Financeiro — cadastro inativo aceito em novo lançamento**: categoria ou operadora desativada ainda podia ser selecionada em um lançamento manual ou lote novo via requisição direta; agora bloqueado (edição de lançamento já existente que mantém uma categoria desativada antes da edição continua permitida).
- **Mensageria — nome com aspas quebrava a tela de opt-in**: nome de contato contendo aspas duplas quebrava o atributo HTML dos botões "Revogar"/"Conceder" na tela de opt-in, permitindo injeção de conteúdo na página para quem a acessasse.
- **Documentos — busca por tipo em Modelos de Documento**: busca não encontrava registros com acentuação diferente da armazenada; corrigido para ficar consistente com a busca já correta na listagem de documentos.
- **Identity — trilha de auditoria não cobria assinatura e certificados ICP**: assinatura digital de documento e importação/revogação de certificado digital (A1/A3) não geravam nenhum registro na trilha de auditoria; agora registradas.
- **Dashboard — bloco de mensagens exposto ao papel profissional**: o card de contagens da fila de mensagens no dashboard não filtrava por papel, expondo dados agregados de um módulo (Mensageria) restrito a administrador/colaborador; agora também restrito.

### Alterado

- **Identity — desligamento do servidor (modo desktop) restrito a administrador**: `/identity/fechar` e `/identity/encerrar` (quando efetivamente desligam o processo, em modo desktop) passam a exigir papel administrador; o logout comum em modo VPS continua disponível a todos os papéis.
- **WhatsApp — versão da Graph API do Meta atualizada**: de v19.0 (desatualizada, sem data de verificação registrada) para v25.0, evitando o fim da janela de suporte da versão anterior; nova checagem consultiva de frescor passa a rodar a cada release.

---

## [1.32.1] — 2026-07-22

### Corrigido

- **Atendimento — botão "Ficha de Evolução" em agendamento concluído sem prontuário**: um agendamento concluído sem nenhum prontuário registrado ainda exibia o botão clicável, levando a um erro 403 ("Operação não permitida para o status atual") ao tentar abrir a ficha; o botão agora fica oculto nesse cenário, permanecendo visível quando já existe ao menos um prontuário.
- **Atendimento — recálculo do "Novo fim" no modal Remarcar**: corrigir o campo "Novo início" não recalculava mais "Novo fim" quando o campo já estava preenchido, exigindo apagar manualmente para o recálculo funcionar; agora o recálculo acontece sempre, e um aviso aparece junto ao campo quando o horário informado (ou o fim calculado a partir dele) fica fora do expediente configurado para o profissional, antes de tentar confirmar a remarcação.
- **Financeiro — casas decimais inconsistentes no campo Valor**: o campo "Valor (R$)" na edição de um lançamento financeiro podia exibir apenas 1 casa decimal (ex.: `150.1`) em vez de sempre 2 (`150.10`); corrigido para sempre exibir com 2 casas decimais.

---

## [1.32.0] — 2026-07-21

### Adicionado

- **Serviços — valor unitário no cadastro**: novo campo Valor (R$) no formulário de serviço, gravado em `servicos.valor_unitario`; passa a ser sugerido automaticamente ao incluir um serviço em um agendamento (modal de inclusão), reduzindo digitação manual do valor particular.
- **Atendimento — operadora no detalhe do agendamento**: linha "Operadora" exibida em Informações da Agenda (tipo atendimento), mostrando "Particular" quando não há operadora vinculada.
- **Atendimento — reconciliação de valores na troca de operadora**: ao alterar a operadora de um agendamento já em atendimento, os valores dos serviços lançados são recalculados automaticamente (zerados ao migrar para convênio, repropostos a partir do catálogo ao voltar para particular), evitando valor particular residual ou zerado indevidamente.

### Corrigido

- **Financeiro — filtro de período do painel**: os períodos "Semana" e "Mês" no painel financeiro consideravam apenas do início do período até hoje, excluindo dias futuros dentro do próprio período; agora cobrem a semana (7 dias) e o mês inteiros.
- **Serviços — valor particular sem duas casas decimais**: valor do serviço exibido sem casas decimais fixas em alguns pontos da UI; padronizado para sempre exibir com 2 casas.
- **Atendimento — modal de Recebimento Particular quebrava sem sugestão de valor**: campo Valor (R$) do modal lançava erro ao renderizar quando não havia sugestão de valor disponível para o agendamento.

---

## [1.31.2] — 2026-07-20

### Corrigido

- **Identity — percentual de comissão em gestão de terceiros**: administrador não conseguia definir a comissão de um profissional gerenciado por ele em `/identity/usuarios/{id}/profissional` — o campo nunca havia sido implementado nessa tela; agora administrador vê e altera o percentual (colaborador apenas visualiza, sem poder alterar nem por POST direto), e a tela de autoatendimento (`/profissional/`) passa a exibir o percentual sempre como somente leitura, mesmo para administrador, evitando autoalteração da própria comissão.
- **Implantação — extensões-alias `.jpeg`/`.tif`/`.heif` rejeitadas no loader de anexos**: o loader de anexos da implantação rejeitava 156 dos 236 anexos de um pacote de teste real (todos `.jpeg`) com "extensão fora da allowlist"; corrigido para reconhecer os aliases homologados desde a v1.23.0.
- **Financeiro — rótulo do botão de baixa**: botão "Confirmar recebimento" na tela de detalhe da transação renomeado para "Confirmar Baixa", alinhado ao termo usado no restante do módulo ("Dar Baixa").

---

## [1.31.1] — 2026-07-15

### Corrigido

- **WhatsApp — configuração exigia restart manual após primeira gravação da chave de cifragem**: em produção, salvar as credenciais do WhatsApp Business pela primeira vez retornava "Erro interno do servidor" — a chave de cifragem (`QUION_WAPP_FERNET_KEY`) era gerada e gravada em `.env`, mas o processo em execução mantinha o valor antigo (vazio) em memória, e a operação falhava indefinidamente até um `systemctl restart` manual; agora a chave gerada é aplicada em memória na mesma chamada, sem exigir restart.

---

## [1.31.0] — 2026-07-15

### Adicionado

- **Módulo Financeiro**: novo fluxo de caixa simplificado — painel com cards (a receber, a pagar, saldo previsto, margem), vencimentos do dia e atrasados, e comissões pendentes; lista gerenciável de operadoras e categorias financeiras (categorias "Atendimentos" e "Comissões" protegidas por `sistema=1`); lançamentos manuais de receita/despesa com baixa, estorno (restrito a administrador) e cancelamento (nunca exclusão física).
- **Financeiro — receita de atendimento particular**: modal integrado à tela de detalhe do agendamento, disponível quando o atendimento está concluído, sem operadora e sem receita ativa vinculada; sugere o valor a partir dos serviços lançados no agendamento (ou do catálogo, ou solicita digitação manual) e suporta parcelamento com ajuste de centavos na última parcela.
- **Financeiro — convênio e lote da operadora**: campo Operadora no agendamento (`NULL` = particular, valores de serviço somem-se somente leitura na UI e no backend quando preenchido); tela de montagem de lote filtra agendamentos concluídos elegíveis por operadora e período, com inclusão de agendamentos fora do período informado.
- **Financeiro — comissões automáticas**: na baixa de uma receita com agendamentos vinculados, gera uma despesa pendente por profissional (rateio proporcional ao valor dos serviços, com fallback igualitário quando não há valor de serviço lançado; percentual 0 não gera lançamento); painel de comissões agrupado por profissional com pagamento em lote, e tela "Minhas Comissões" para o papel profissional.
- **Profissional — percentual de comissão**: novo campo em Dados Profissionais (0–100%), editável apenas por administrador.
- Toda mutação do módulo Financeiro é registrada na trilha de auditoria (`transacao_financeira`, `operadora`, `categoria_financeira`).

### Alterado

- **Menu lateral — reorganização**: Dashboard passa a integrar o grupo "Atendimento"; Operadoras e Categorias migram do grupo "Financeiro" para "Cadastros"; "Minhas Comissões" (papel profissional) passa a ficar no grupo de conta/configurações.

---

## [1.30.1] — 2026-07-14

### Corrigido

- **Atendimento — contexto da agenda multiusuário perdido após ações**: para os papéis administrador/colaborador com 2 ou mais profissionais elegíveis, qualquer ação sobre um agendamento (mudar status, reabrir, remarcar, converter tipo, editar) ou o simples clique em um evento do calendário derrubava o usuário de volta para a tela de seleção de profissional, perdendo o contexto visual da agenda; agora o profissional ativo é propagado em todos esses fluxos.

---

## [1.30.0] — 2026-07-14

### Adicionado

- **Auditoria — trilha de ações do usuário**: novo registro append-only e imutável de ações administrativas e clínicas (identidade/usuários, pessoas/pacientes/pessoas jurídicas, prontuários, atendimento/agendamentos, calendário, documentos, serviços, profissional, WhatsApp, importação), com tela de consulta (`/identity/usuarios/auditoria`) restrita a administrador — filtros por usuário, entidade, ação, origem e período, com expansão dos dados antes/depois.

### Alterado

- **Profissional — cadastro obrigatório**: ocupação, especialidade e identidade profissional passam a ser obrigatórios ao salvar, nas duas telas de cadastro/edição.
- **Atendimento — elegibilidade de agendamento**: profissionais sem cadastro em "Profissional" ou sem horário ativo deixam de aparecer como opção ao agendar, sendo direcionados ao cadastro faltante.

### Corrigido

- **Identidade — certificado A3 em instalação VPS**: o formulário de importação de certificado A3 (token/smart card) ficava disponível mesmo em instalação VPS, onde nunca funciona; agora fica oculto (com nota explicativa orientando A1) e o endpoint correspondente é bloqueado com erro claro. Certificado A3 já ativo em VPS passa a exibir alerta orientando a substituição.
- **Auditoria e correlatos — filtro "Todos" causava erro 422**: selecionar "Todos" no filtro de usuário nas telas de auditoria, fila de mensagens e fila do WhatsApp enviava um parâmetro vazio que o servidor rejeitava; agora é tratado corretamente.
- **Mensageria — texto de convite/criação de acesso**: removida menção redundante a "a nossa plataforma de gestão" nas mensagens enviadas ao convidar ou criar acesso de um usuário.

---

## [1.29.0] — 2026-07-13

### Corrigido

- **Identidade/Pessoas — controle de acesso (RBAC/ownership)**: listagem/detalhe/edição de pessoas, perfil clínico de pacientes e o router do WhatsApp passam a exigir o papel adequado; o perfil clínico agora também exige que o profissional tenha ao menos um agendamento próprio com o paciente. `GET /api/pacientes` passa a filtrar por profissional autenticado. Geração de nova senha não pode mais ser usada para sequestrar a conta do administrador.
- **WhatsApp — configuração perdida na troca de administrador**: transferir o papel de administrador deixava a integração do WhatsApp Business parar de funcionar silenciosamente, pois a configuração cifrada permanecia associada ao ex-administrador; agora é movida na mesma transação.
- **WhatsApp — pausa por bloqueio de token repetia a cada mensagem**: após erro de token, a pausa de 5 minutos era reaplicada a cada mensagem processada em vez de uma única vez por ciclo do dispatcher.
- **WhatsApp — mensagem presa em "processando"**: falha inesperada na checagem de opt-in ou na busca do anexo deixava a mensagem presa até reiniciar o serviço; agora volta para "pendente" e é reprocessada.
- **WhatsApp — bypass da validação de opt-in**: era possível enfileirar mensagem sem `pessoa_id`, contornando a checagem de opt-in; o enfileiramento agora sempre passa pela camada de serviço que aplica essa validação.
- **WhatsApp — robustez do worker assíncrono**: falha ao iniciar o túnel (ex.: hash SHA256 divergente) não derruba mais a aplicação inteira — apenas o recebimento de webhooks fica indisponível; falha ao processar um lembrete ou um template de mensagem não interrompe mais os demais no mesmo ciclo.
- **Mensageria — índices ausentes em `mensagem_fila`**: recriações de tabela em migrations anteriores haviam eliminado dois índices usados pelo polling do dispatcher e pelo cancelamento de mensagens por agendamento, causando varredura completa da tabela.
- **Identidade — e-mail inválido aceito em convites e "tornar usuário"**: formatos como `"a@@b"` ou `"usuario@"` eram aceitos por uma checagem frouxa; agora usam o mesmo padrão de validação já aplicado nos demais cadastros.
- **Identidade — convite duplicado para o mesmo e-mail**: um convite pendente e válido agora bloqueia a criação de um novo convite para o mesmo e-mail.
- **Identidade — ativar/desativar usuário sem feedback de erro**: uma falha ao ativar/desativar um usuário era silenciada na interface; agora exibe a mensagem de erro correspondente.
- **Implantação — reexecução podia duplicar dados clínicos**: rodar `--executar` novamente com um pacote já implantado com sucesso podia duplicar agendamentos, prontuários, documentos e anexos; a reexecução agora é bloqueada. `--dry-run` passa a validar anexos (formato, tamanho, assinatura) sem gravar em disco.
- **Serviços — importação em lote travava em erro de rede**: falha de rede durante análise/confirmação deixava o spinner travado indefinidamente; agora exibe erro com botão "Tentar novamente".
- **Atendimento — parâmetros `view`/`data` não validados**: valores arbitrários na URL de `GET /atendimento` podiam chegar sem validação ao script do calendário ou causar erro 500 na visão "mês"; agora `view` é restrito a dia/semana/mês e `data` é validada com fallback para hoje.
- **Deploy — chave de cifragem do WhatsApp ausente no provisionamento**: novos clientes multicliente não recebiam uma `QUION_WAPP_FERNET_KEY` própria no provisionamento; agora é gerada por cliente.

---

## [1.28.0] — 2026-07-10

### Adicionado

- **Identidade — tela de detalhe do usuário**: nova tela (`/identity/usuarios/{id}`) reúne as ações antes disponíveis apenas na listagem (Dados Profissionais, Horários, Tornar Administrador) e adiciona "Gerar nova senha", com confirmação e modal de credenciais.
- **Pessoas — botão "Tornar usuário"**: administradores e colaboradores podem converter uma pessoa já cadastrada em usuário diretamente pela ficha da pessoa, sem passar pelo fluxo de convite por e-mail.

### Corrigido

- **Configurações — badge de ambiente incorreto em produção**: em instâncias VPS (produção), a tela `/identity/configuracoes` exibia "Ambiente de Desenvolvimento" por engano. O badge agora identifica corretamente o ambiente (Desenvolvimento/Produção) e passa a exibir também a versão instalada.
- **Identidade — sessão ativa não era forçada a trocar senha**: quando um administrador gerava uma nova senha para um usuário com sessão já aberta, o sistema não forçava a troca no próximo acesso até o cookie expirar ou o usuário fazer logout. Agora a troca é exigida imediatamente.
- **Navegação — item "Pessoas" e aba "Mensagens" visíveis para o papel profissional**: o item de menu "Pessoas" (grupo Cadastros) e a aba "Mensagens" do Dashboard apareciam para qualquer papel, sem a mesma restrição já aplicada a outros itens; agora ficam ocultos para o papel profissional, e o cabeçalho do grupo Cadastros some quando todos os itens internos ficam ocultos.

---

## [1.27.0] — 2026-07-09

### Adicionado

- **Identidade — tela dedicada de convites**: convites pendentes deixam de ficar embutidos na tela de usuários e passam a ter tela própria (`/identity/usuarios/convites`), acessível por item de menu dedicado em "Conta". A listagem agora exibe um botão para copiar a mensagem de boas-vindas com o link de convite, inclusive para convites já criados anteriormente — antes o link nunca era exposto na interface.

### Corrigido

- **Identidade — erro 500 ao aceitar convite com CPF/e-mail já cadastrado**: `POST /identity/aceitar-convite/{token}` retornava erro interno do servidor em vez de mensagem de validação quando o CPF ou e-mail informado no auto-cadastro já existia; agora exibe mensagem clara e permite tentar novamente com os dados corrigidos.

---

## [1.26.0] — 2026-07-09

### Adicionado

- **Agendamentos, documentos e mensagens — busca do profissional responsável**: as telas de listagem de agendamentos, documentos e mensagens passam a permitir buscar por profissional responsável (nome ou registro) e exibem esse profissional junto a cada registro.
- **Agenda — seleção de agenda por profissional**: administradores e colaboradores com 2 ou mais profissionais cadastrados agora escolhem qual agenda visualizar (`/atendimento/selecionar-profissional`); cada agenda mostra o expediente e os agendamentos apenas do profissional selecionado.

### Alterado

- **Agendamento — campo "Profissional responsável"**: na criação de agendamentos, o campo deixa de ser uma lista fixa (`<select>`) e passa a ser um campo de busca por nome ou registro, no mesmo padrão já usado para "Paciente".
- **Agenda — visão consolidada substituída por agenda individual**: administradores e colaboradores deixam de ver os agendamentos de todos os profissionais no mesmo grid; passam a visualizar a agenda de um profissional por vez. Com apenas 1 profissional cadastrado, a seleção continua automática e nenhuma tela nova aparece.

### Corrigido

- **Deploy — rsync no Windows**: `deploy/enviar-codigo.ps1` falhava ao enviar código para o VPS a partir do Windows, pois caminhos como `C:\...` chegavam crus ao rsync (MSYS2), que interpretava `C:` como host remoto. Caminhos agora são convertidos para o formato `/c/...` antes de montar o comando.

---

## [1.25.0] — 2026-07-09

### Adicionado

- **Identidade — múltiplos usuários por instância**: o QiON deixa de ser restrito a um único usuário. Administradores podem convidar novos usuários (profissional/colaborador), ativar/desativar acessos e transferir o papel de administrador. Cada papel tem visibilidade e permissões próprias: profissionais veem apenas seus próprios agendamentos, documentos e prontuários; administradores e colaboradores podem visualizar registros de qualquer profissional (edição e assinatura seguem exclusivas do dono). Itens de menu e seções exclusivas (dados da empresa, WhatsApp) ficam ocultos para quem não tem o papel correspondente.
- **Agendamento, documentos e mensagens — seleção do profissional responsável**: administradores e colaboradores passam a escolher o profissional responsável ao criar agendamentos, documentos e mensagens, em vez de a autoria ser sempre implícita.
- **Implantação — mapeamento de profissional responsável**: a migração técnica de sistema legado agora resolve e grava o profissional responsável real de cada agendamento, documento, prontuário e anexo, em vez de atribuir tudo a um único usuário.
- **Implantação — status real dos agendamentos legados**: a importação de agendamentos passa a exigir e validar a coluna `status` do CSV (`04_agendamentos.csv`), preservando o status real do sistema legado (agendado, concluído, faltou, etc.) em vez de gravar todos os registros como `concluido`.
- **Deploy — provisionamento de clientes multicliente**: novo script `deploy/provisionar_cliente.py` cria Droplets dedicadas para clientes adicionais a partir de uma imagem-base, com atualização de código via `git fetch`/`git checkout` de tag.

### Alterado

- **WhatsApp — configuração migrada para o banco**: a configuração do WhatsApp Business (antes em variáveis de ambiente `wapp_*`) passa a ser gravada no banco, cifrada e exclusiva do administrador; passa a valer no próximo ciclo do worker, sem reiniciar o servidor. Instâncias já em produção precisam rodar `scripts/migrar_whatsapp_env_para_db.py` uma vez para migrar a configuração existente do `.env`.

### Corrigido

- **Calendário — campo padrão não aparecia**: ao editar ou criar um evento do tipo FIXO/MOVEL, o campo "padrão" não era exibido devido a uma classe CSS que sobrepunha o estilo inline; corrigido para usar `classList` consistente com o restante do projeto.

---

## [1.24.6] — 2026-07-06

### Corrigido

- **Produção — logout derrubava o servidor para todos os usuários**: os botões "Encerrar sessão" e "Fechar" na barra lateral chamavam a mesma rotina de desligamento do servidor (`os.kill` com `SIGINT`), recurso pensado para o modo desktop monousuário. Em produção (VPS compartilhado), isso significava que qualquer usuário autenticado que clicasse em "Encerrar sessão" — uma ação normal de logout — interrompia o serviço para todos os demais usuários (erro 502 no Cloudflare). Agora, quando `QUION_SECURE_COOKIES=true` (produção): "Fechar" fica oculto e inoperante; "Encerrar" continua funcionando como logout normal, sem desligar o servidor. Comportamento desktop (`QUION_SECURE_COOKIES=false`) inalterado.

---

## [1.24.5] — 2026-07-05

### Corrigido

- **Launcher — primeira execução silenciosa**: ao concluir o wizard ou iniciar o QiON (manualmente ou junto com o Windows), o servidor subia em segundo plano na bandeja do sistema, mas o navegador nunca abria sozinho — só ao clicar em "Abrir QiON" no ícone da bandeja. Dava a impressão de que o aplicativo não tinha sido executado. Agora o navegador abre automaticamente assim que o servidor fica pronto, em qualquer início do QiON.

---

## [1.24.4] — 2026-07-05

### Corrigido

- **Instalação nova — banco de dados**: em qualquer máquina sem a pasta de dados já criada (instalação nova ou `QUION_DATA_DIR` apontando para um caminho inexistente), o QiON falhava ao iniciar com "unable to open database file". A pasta de dados agora é criada automaticamente antes de qualquer acesso ao banco. Regressão introduzida na remoção da infraestrutura OneDrive (v1.15.0), que deixou de criar essa pasta.

---

## [1.24.3] — 2026-07-05

### Corrigido

- **Wizard de primeira execução**: o passo "Verificando OneDrive" ainda referenciava módulos removidos na descontinuação da sincronização via OneDrive, travando a instalação em qualquer máquina nova com o erro "No module named 'app.onedrive'". O wizard agora segue direto de "Bem-vindo" para "Tipo de instalação" (2 passos), sem depender de OneDrive.

---

## [1.24.2] — 2026-07-05

### Corrigido

- **Pessoas/Pacientes — CPF duplicado**: cadastrar ou editar uma pessoa com um CPF já cadastrado no banco agora exibe a mensagem "CPF já cadastrado para outra pessoa" em vez de "Erro interno do servidor", nos formulários de Pessoas e Pacientes (novo, novo-inline e editar).
- **Pessoas Jurídicas — CNPJ duplicado**: cadastrar ou editar uma pessoa jurídica com um CNPJ já cadastrado no banco (de qualquer usuário) agora exibe a mensagem "CNPJ já cadastrado no sistema" em vez de "Erro interno do servidor".

---

## [1.24.1] — 2026-07-04

### Corrigido

- **Listas gerenciáveis — retorno à linha de origem**: ao voltar de uma tela de detalhe ou edição (Agendamentos, Pessoas, Pacientes, Serviços, Calendário, Pessoas Jurídicas, Modelos de Documento, Modelos de Prontuário e Fila de Mensagens) sem salvar, ou usando o botão "Ver", o sistema agora rola até a linha do registro de origem e a destaca. Antes, esse retorno só funcionava depois de salvar uma edição com sucesso; em Pessoas e Pacientes o botão "Ver" sempre levava de volta à primeira página da lista, e em Pessoas Jurídicas a página corrente nunca era preservada.
- **Acessibilidade — listas dinâmicas**: containers de resultado que atualizam via busca/paginação (Agendamentos, Documentos, Documentos por pessoa, Relatório de Atendimentos, Auditoria WhatsApp, Mensagens Recebidas) passam a anunciar a atualização a leitores de tela.
- **PWA — modo offline**: corrigido erro `ERR_FAILED` no fallback de rede que podia deixar a página em branco em vez de exibir a tela de "sem conexão".

---

## [1.24.0] — 2026-07-04

### Adicionado

- **Importação CSV — Calendário, Modelos de Prontuário e Modelos de Documento**: as três telas ganham fluxo de importação em massa via CSV (analisar → confirmar), reaproveitando o motor genérico já usado em Serviços.
- **Implantação — migração técnica de sistema legado**: novo script de linha de comando (`scripts/implantacao.py`) para migrar dados históricos (pessoas, pacientes, serviços, agendamentos, prontuários, documentos e anexos) de um sistema legado para o QiON na implantação de um novo cliente, com validação de pacote em `--dry-run`, backup automático do banco antes de `--executar`, rollback em caso de falha e relatório de execução em log. Ver `docs/archive/manual_implantacao_migracao.md`.

### Corrigido

- **Documentos — PDF**: o endereço do paciente (`endereco_pessoa`) exibido no PDF agora recebe a mesma formatação em title case já aplicada ao nome, evitando texto em CAIXA ALTA quando os campos de endereço estão cadastrados dessa forma.

---

## [1.23.0] — 2026-07-03

### Adicionado

- **Perfil Clínico — anexos e Galeria**: homologados os tipos DOC, ODT, RTF, CSV, XLS, ODS, BMP, TIFF/TIF, HEIC/HEIF, DICOM e ZIP no upload de anexos do atendimento, além dos já aceitos (PDF, JPEG, PNG, WebP, GIF, DOCX, XLSX, TXT). Imagens em HEIC/HEIF e TIFF passam a ter uma prévia gerada automaticamente para exibição na Galeria — o download continua servindo sempre o arquivo original.

### Alterado

- **Anexos — validação de upload**: o tipo do arquivo enviado passa a ser conferido pelo conteúdo real (assinatura de bytes/decodificação de imagem), não apenas pelo `Content-Type` declarado pelo navegador, reduzindo o risco de upload de arquivo malicioso disfarçado de um tipo permitido.
- **Atendimento — anexar arquivos**: o seletor de arquivos do sistema operacional agora sugere apenas as extensões homologadas.

---

## [1.22.1] — 2026-07-03

### Corrigido

- **Documentos — assinatura ICP-Brasil**: corrigido erro `A validation context must be provided...` que impedia toda assinatura ICP-Brasil (A1/A3) em ambientes com TSA configurada (padrão do sistema); a incorporação de informação de validação/revogação (LTV) permanece exclusivamente a cargo do upgrade B-T→B-LT já existente.
- **Documentos — listagem contextual por pessoa**: o botão "← Voltar" deixava de apontar para a Ficha do Paciente/Detalhes do Agendamento assim que o usuário navegava para editar, finalizar ou visualizar um documento e retornava; a origem da navegação agora é preservada em toda a cadeia do módulo (busca, paginação, edição, finalização, reabertura, remoção, cancelamento e assinatura ICP-Brasil).
- **Documentos — "Finalizar"**: ao finalizar um documento dentro do fluxo contextual, o sistema agora permanece na página do próprio documento — onde seguem ações como assinar ICP-Brasil, imprimir ou enviar por WhatsApp — em vez de pular direto para a listagem.
- **Documentos — "Assinar com ICP-Brasil"**: o botão "← Voltar", após assinar, voltou a retornar para a Ficha do Paciente/Detalhes do Agendamento em vez da listagem geral de documentos.

---

## [1.22.0] — 2026-07-03

### Adicionado

- **Documentos — filtro contextual por pessoa**: novo botão "Documentos" nas telas de Ficha do Paciente e Detalhes do Agendamento, levando a uma listagem de documentos já filtrada para a pessoa do paciente (nome em destaque, sem a coluna "Pessoa", busca sem filtrar por nome). Se a pessoa ainda não tiver nenhum documento cadastrado, o sistema abre diretamente o formulário de novo documento com a pessoa pré-vinculada; ao finalizar/reabrir/remover/cancelar um documento a partir desse fluxo, o retorno é para a mesma listagem contextual.

### Corrigido

- **Filtros de status (Agendamentos, Documentos, Mensageria — fila e opt-in, Perfil Clínico)**: desmarcar manualmente todos os badges de status agora exibe corretamente "nenhum resultado", em vez de reaplicar o filtro padrão; a paginação passa a preservar os badges de status marcados.
- **Perfil Clínico — busca de documentos**: o fallback de status padrão passa a valer também na rota de busca (antes só era aplicado na carga inicial da aba).

### Alterado

- **Filtros de status**: badges de status movidos para dentro do formulário de filtros (Agendamentos, Documentos, Mensageria, Perfil Clínico), com ajuste visual (`.chips-section` ocupa 100% da largura do form) e novos ícones em `section-title` e no botão "Limpar" do relatório de agendamento.

---

## [1.21.0] — 2026-07-02

### Adicionado

- **Perfil Clínico — visualizador de imagens da Galeria**: a aba Galeria agora exibe uma linha do tempo agrupada por atendimento (data + serviço(s) realizados), com um visualizador em tela cheia (`QiON.GaleriaViewer`) com filmstrip, navegação por teclado, zoom/pan, rotação, ajustes de brilho/contraste, inversão de cores, comparação lado a lado, painel de metadados (em modal, no padrão canônico) e download do arquivo original.
- **Galeria — filtros**: novos filtros de busca por profissional (nome ou identidade/CRM) e por intervalo de datas, seguindo o mesmo padrão visual já usado em Agendamentos.

### Corrigido

- **Segurança — XSS armazenado**: nomes de paciente/agenda são escapados antes da inserção no DOM em `offline.js`.
- **WhatsApp — fila de mensagens**: escritas na fila passam a usar transação explícita (`BEGIN IMMEDIATE`) em todos os pontos, eliminando janela de corrida sob processamento concorrente; o lote para de ser processado quando o token expira (evitando perda em cascata) e exceções não mapeadas no envio não deixam mais mensagens presas em "processando".
- **WhatsApp — webhook**: comparação do token de verificação passa a ser resistente a timing attack; payloads JSON válidos porém malformados (lista/número no lugar de objeto, campo de mensagem nulo) não derrubam mais o processamento.
- **WhatsApp — lembretes**: checagem de idempotência do agendador de lembretes voltou a funcionar (referenciava um status inexistente no schema).
- **WhatsApp — status do túnel**: verificação de saúde reflete o estado real do processo `cloudflared`, em vez de sempre reportar OK mesmo com o túnel indisponível.
- **WhatsApp — templates**: listagem de templates da API Meta passa a percorrer todas as páginas de resultado, em vez de parar nas primeiras 250.
- **Dashboard**: nova tentativa após erro em um bloco voltava a mirar sempre o primeiro bloco da página, em vez do bloco que falhou.
- **Agendamentos — cadastro rápido**: botão de confirmação é desabilitado durante o cadastro rápido de paciente, evitando cadastro duplicado em duplo clique.
- **Documentos — lista**: rótulo "Assinar" só aparece quando a assinatura é de fato possível; documentos finalizados sem certificado ativo exibem "Ver".
- **Documentos — PDF**: CNPJ agora aparece rotulado ("CNPJ: ...") no cabeçalho.
- **Instalação/atualização**: violação de integridade referencial introduzida por uma migration interrompe a inicialização em vez de ser descartada silenciosamente.

### Alterado

- **API — códigos de erro HTTP**: conflitos de agendamento, cancelamento de mensagem e bloqueios de permissão passam a retornar `409 Conflict` (antes `422`/`403`); alguns endpoints passam a diferenciar corretamente `404` de `403`. Relevante para integrações externas que consomem a API do QiON.
- **Validações de formulário**: mensagens de erro de alguns formulários (Pessoas, Documentos, Mensageria, Calendário) mudam pontualmente de formato, refletindo validação consolidada nos schemas.
- **Galeria — regra de exibição**: por padrão, somente imagens de atendimentos com status "Concluído" são exibidas na Galeria clínica.
- **Perfil Clínico — aba Agendamentos**: coluna Status movida para o final da tabela.
- **Documentos — PDF**: bloco de endereço passa a ser exibido antes dos dados de contato no cabeçalho da pessoa.
- **Buscas com filtro**: indicador de carregamento adicionado às buscas de Documentos, Mensageria e demais abas do Perfil Clínico que ainda não tinham, por consistência com as demais telas.

---

## [1.20.0] — 2026-06-29

### Adicionado

- **Sidebar — logomarca oficial**: ícone substituído pela logomarca PNG do QiON; ícone multi-resolução e manifest PWA atualizados para instalação correta como PWA.
- **Mensageria — acesso ao WhatsApp**: botão de acesso direto ao módulo WhatsApp adicionado ao cabeçalho da fila de mensagens.

### Corrigido

- **Uploads — cache de imagem no browser**: logomarca e assinatura agora recebem nome único por upload (sufixo de timestamp), forçando o browser a buscar a nova imagem imediatamente após o re-upload.
- **Sidebar — contraste WCAG AA**: cor do item ativo e token `nav-bg` ajustados para atender contraste mínimo WCAG AA.
- **Configurações — horários**: campos obrigatórios de horário passam a ser validados; crash HTTP 500 ao salvar configurações incompletas corrigido.

### Alterado

- **Terminologia — Prontuário → Ficha de Evolução**: toda a interface do módulo de prontuários renomeia "Prontuário/Prontuários" para "Ficha de Evolução / Evolução do Tratamento"; modelos passam a se chamar "Modelos de Evolução".
- **Sidebar — navegação**: itens "Empresas" e "Serviços" reordenados; grupo "Integrações" removido da sidebar (WhatsApp acessível via fila de mensagens).

---

## [1.19.0] — 2026-06-28

### Adicionado

- **Documentos — botão Finalizar no cabeçalho**: botão "Finalizar" adicionado ao cabeçalho da tela de visualização do documento (status `rascunho`), eliminando a necessidade de rolar até o rodapé.

### Corrigido

- **Documentos — botões da lista por status**: lista de documentos exibe botões corretos por status (`rascunho`: Editar + Finalizar; `finalizado`: Assinar; demais: Ver); retorno à página correta após editar.
- **Atendimento — botão Voltar**: botão "← Voltar" no detalhe do agendamento respeita a aplicação de origem.

### Alterado

- **PDF de documentos — assinatura**: nome do profissional na assinatura do PDF exibe prefixo "Doutor(a)".
- **PDF de documentos — cabeçalho**: CNPJ/CPF removido do cabeçalho do PDF.

---

## [1.18.0] — 2026-06-27

### Adicionado

- **Múltiplas pessoas jurídicas** (migration 045): suporte a múltiplas PJs por usuário com seleção de PJ ativa; novo módulo `/pessoas-juridicas/` com CRUD completo (listar, criar, editar, logomarca, ativar/desativar).

### Corrigido

- **Prontuários — conteúdo obrigatório**: criar e editar prontuário agora exige conteúdo não vazio; submissão em branco é rejeitada com mensagem de erro no formulário.
- **Formulários de edição de modelo (documentos e prontuários)**: erros de validação retornam o formulário preenchido com a mensagem de erro em vez de uma resposta HTTP de texto puro.

### Alterado

- **`identity/pj`**: rotas de pessoa jurídica em `/identity/pj` redirecionam para o novo módulo `/pessoas-juridicas/`.

---

## [1.17.0] — 2026-06-26

### Adicionado

- **Atendimento — consentimento WhatsApp inline**: widget de opt-in exibido diretamente na ficha do agendamento quando o paciente tem telefone válido mas sem consentimento ativo; endpoint `POST /atendimento/{id}/optin-conceder` registra o consentimento sem sair da tela.
- **Status de documentos em português**: tabela de documentos e badge da tela de visualização exibem "Rascunho", "Finalizado", "Assinado" e "Cancelado" em vez dos valores brutos do banco.

### Corrigido

- **Sidebar — estado inicial sem flickering**: estado de colapso e grupos da sidebar agora são aplicados pelo servidor via cookies (`qion_sidebar_collapsed`, `qion_group_*`), eliminando flash de layout na carga inicial da página.

### Alterado

- **Atendimento — botões de reenvio WhatsApp**: "Reenviar confirmação" e "Reenviar lembrete" só são exibidos quando o paciente possui consentimento WhatsApp ativo (opt-in).
- **Mensageria — navegação**: links reordenados na barra de ações da fila; "Audit Log" renomeado para "Auditoria".

---

## [1.16.0] — 2026-06-25

### Adicionado

- **Mensageria — template params**: formulário de parâmetros de templates WhatsApp com preview de mensagem substituída no formulário de nova mensagem e no detalhe da fila.
- **Mensageria — pre-fill por pessoa**: formulário de nova mensagem aceita `?numero=` e `?pessoa_id=` como parâmetros de query para pré-preenchimento a partir de outros contextos (ex.: ficha da pessoa).
- **Mensageria — inline optin widget**: widget de opt-in/opt-out suporta modo embutido (`inline=true`) para uso dentro do formulário de fila sem abrir tela separada.
- **Mensageria — audit log filtrado por mensagem**: tela de detalhe da mensagem exibe log de auditoria filtrado pela mensagem específica (parâmetro `mensagem_fila_id`).
- **Pessoas — telefone no autocomplete**: campo `telefone` incluído na busca de autocomplete e na resposta do endpoint `POST /pessoas/novo-inline`.

### Alterado

- **Mensageria — listagem de templates**: apenas templates com status `APPROVED` são exibidos no formulário de envio (substitui `listar_templates` por `listar_templates_aprovados`).
- **Mensageria — preview de mensagem**: detalhe e formulário de edição da fila exibem preview do corpo da mensagem com variáveis substituídas pelos valores de `template_params`.

---

## [1.15.0] — 2026-06-25

### Adicionado

- **Mensageria — mensagens recebidas**: nova tela e endpoints para visualização de mensagens WhatsApp recebidas (`mensageria/mensagens-recebidas/`).
- **Mensageria — audit-log**: seção de auditoria de mensagens com listagem e filtros por período (`mensageria/audit-log/`).
- **Envio de documentos via WhatsApp**: coluna `doc_arquivo_id` em `mensagem_fila` (migration 041) associa um arquivo de documento ao envio; partial `modal_enviar_whatsapp.html` na tela de visualização de documentos.
- **WhatsApp — configuração integrada**: nova tela `identity/whatsapp_config.html` centraliza a configuração da integração Meta WhatsApp Business API.
- **Template `finalidade`** (migration 042): coluna `finalidade` em `wapp_templates` designa qual template serve a cada papel automático (`confirmacao_agendamento`, `lembrete_consulta`, `envio_documento`); constraint `UNIQUE WHERE NOT NULL` garante unicidade por papel.
- **Dashboard**: novos blocos `bloco_documentos` e `bloco_mensagens` na página inicial.
- **Página offline aprimorada**: `offline.html` com `offline.css` e `offline.js` dedicados integrados à PWA.

### Alterado

- **`mensagem_fila.agendado_para`** (migration 040): coluna passa a ser `NOT NULL DEFAULT CURRENT_TIMESTAMP`; registros sem agendamento explícito recebem `criado_em` como backfill.

### Removido

- **Subsistema OneDrive/sync descontinuado**: módulos `app/onedrive/`, `app/sync/` (heartbeat, lock_manager, network_monitor, offline_mode, onedrive_bootstrap, recovery), router `/sync`, `app/bootstrap.py` e `app/bootstrap_conflito.py` removidos. OneDrive não é suportado como backend de dados.
- **Coluna `onedrive_conta`** removida da tabela `usuarios` (migration 043).

### Corrigido

- **Sentinel `1970-01-01`** (migration 044): valores sentinela em `agendamento_servicos.atualizado_em` substituídos pelo respectivo `criado_em`.

---

## [1.14.0] — 2026-06-22

### Adicionado

- **Módulo Profissional** (`/profissional`): novo domínio para dados profissionais do usuário — ocupação, especialidade, número de registro e imagem de assinatura/rubrica; migration 034, router, service, repository e template dedicados.
- **Certificados ICP-Brasil** (`identity/certificado`): cadastro e gerenciamento de certificados digitais A1 (PFX cifrado com Fernet) e A3/PKCS#11 (token de hardware); migrations 036–037, services `certificados_icp`, `icp_trust` e `pkcs11_signer`.
- **Assinatura ICP de documentos**: service `documentos_icp` integra assinatura digital ao ciclo de vida do documento; artefatos armazenados na nova tabela `documentos_arquivos` (migration 035, tipo `assinado_icp`).
- **Geração de PDF**: service `documentos_pdf` renderiza documentos em PDF via Jinja2 + WeasyPrint; template `documentos/pdf.html` e CSS `static/css/pdf.css`.
- **Verificação de autenticidade** (`/documentos/{id}/verificar`): tela que valida a integridade de um documento pelo código hash SHA-256.
- **Alterar senha**: nova tela e JS dedicados (`identity/alterar_senha.html`, `alterar-senha.js`) — substitui o formulário inline da página de configurações.
- **Scripts ICP**: `scripts/icp_bundle.py` (empacotamento de cadeia de confiança ICP-Brasil) e `scripts/icp_schedule.py` (agendamento de renovação de certificados).

### Alterado

- **Status de documentos** (migration 038): status `assinado` (finalização interna) renomeado para `finalizado`; novo status `assinado` passa a representar exclusivamente assinatura ICP-Brasil. Ciclo: `rascunho → finalizado → assinado → cancelado`.
- **`documentos` + `fonte_cabecalho`** (migration 039): coluna `fonte_cabecalho TEXT NOT NULL DEFAULT 'auto'` persiste a fonte de cabeçalho do modelo de origem, corrigindo bug na geração de PDF.
- **`documentos_arquivos`** (migration 035): nova tabela centraliza artefatos físicos (impressão PDF e assinatura ICP) vinculados a documentos.

---

## [1.13.0] — 2026-06-20

### Adicionado

- **Migration 033** (`033_documentos_assinado_por.sql`): coluna `assinado_por INTEGER REFERENCES usuarios(id) ON DELETE SET NULL` na tabela `documentos` — registra o usuário que assinou o documento.
- **Assinatura de documentos**: endpoints `GET/POST /{documento_id}/assinar` permitem assinar um documento em nome de um usuário; campo `assinado_por` é gravado e exibido na visualização.
- **Reabertura e remoção de documentos**: novas operações `reabrir` e `remover` no serviço e router de documentos.
- **JS modular — novas páginas**: `static/js/pages/dashboard.js` e `static/js/pages/mensageria-fila-form.js` adicionados ao bundle de páginas JS.
- **Conformance tooling**: `scripts/check_conformance.py` (orquestrador unificado) e `scripts/claude_conformance_hook.py` (hook PostToolUse/Stop para o Claude Code); `.githooks/` com hooks de pre-commit.

### Corrigido

- **Documentos — double-encoding UTF-8**: partial `partials/documentos/lista.html` renderizava caracteres acentuados com dupla codificação; corrigido para saída canônica.

---

## [1.12.0] — 2026-06-19

### Adicionado

- **Biblioteca de macros Jinja2** (`partials/_macros/ui.html`): macros canônicos `page_header` e `ativo_badge` — substituem código HTML repetido nos templates de todas as telas.
- **Script `scripts/check_html_conformance.py`**: verificador de conformidade de templates que detecta violações H1–H8 e retorna exit code 1 em caso de infração.

### Alterado

- **Reorganização de partials**: templates `_linha.html` de quatro domínios (calendário, documentos, prontuários, serviços) movidos para `partials/<domínio>/linha.html`; routers atualizados.
- **Partial de paginação**: `partials/_paginacao.html` renomeado para `partials/paginacao.html`; referências internas atualizadas.

### Corrigido

- **Dashboard**: bloco de JavaScript movido para `{% block extra_scripts %}` (estava renderizado fora do bloco correto).

---

## [1.11.0] — 2026-06-19

### Adicionado

- **Migration 032** (`032_audit_columns.sql`): coluna `atualizado_em TEXT NOT NULL` em `agendamento_servicos` e `mensagem_fila` para rastreio de última modificação; registros pré-existentes recebem sentinela `1970-01-01 00:00:00` (SQLite não aceita `DEFAULT CURRENT_TIMESTAMP` em `ALTER TABLE ADD COLUMN NOT NULL`).
- **JS modular** (`static/js/modules/`, `static/js/pages/`, `qion.js`, `sw-register.js`): frontend JavaScript reestruturado em módulos independentes por domínio — substitui os arquivos monolíticos `app.js`, `htmx_helpers.js`, `notifications.js` e `validation.js`.
- **Novos testes**: `tests/routers/test_agendamentos.py`, `tests/routers/test_dashboard.py`, `tests/routers/test_sync.py`, `tests/services/test_mensageria.py`.

### Corrigido

- **Agendamento — validação de serviços**: `agendar()` e `atualizar()` rejeitam `quantidade ≤ 0` e `valor < 0` com `ValueError` antes de qualquer escrita no banco.
- **Agendamento — guard de duração**: endpoint de slots e `calcular_slots_disponiveis()` rejeitam `duracao ≤ 0` retornando lista vazia (router) ou `ValueError` (service).
- **Agendamento — chamada `agora()`**: corrigida referência indevida à variável `agora` (que é uma função) no endpoint de detalhes; era `agora.isoformat(...)`, passou a ser `agora().isoformat(...)`.
- **Agendamento — `data_hora_inicio`/`data_hora_fim`**: `atualizar()` usa `.get()` com `.strip()` para evitar `KeyError` em payloads parciais.
- **Mensageria — rollback em opt-in/opt-out**: `optin_conceder` e `optin_revogar` agora executam `conn.rollback()` em caso de exceção no bloco `BEGIN IMMEDIATE`.
- **Mensageria — `pessoa_id` inválido**: parsing de `pessoa_id` captura `ValueError` e retorna 422 em vez de propagar exceção interna.
- **Documentos — resposta de erro em modelos**: `POST /documentos/modelos/novo` retorna 422 com mensagem de validação; `POST /documentos/modelos/{id}/editar` distingue 404 ("não encontrado") de 422 (falha de validação).

---

## [1.10.0] — 2026-06-19

### Adicionado

- **Gestão de consentimentos WhatsApp (opt-in)**: nova tela `/mensageria/optin` com listagem paginada e busca por nome/telefone; widget de consentimento exibido na ficha de cada pessoa; serviço `optin_manager.py` com `verificar_optin`, `registrar_optin`, `registrar_optout` (async e sync) — todos registram entrada no `wapp_audit_log`.
- **Partial `anexos_tabela.html`** (`partials/atendimento/`): exibe a lista de anexos do agendamento via HTMX, sem recarregamento de página.
- **Migration 030** (`030_pessoas_nome_nonnull.sql`): recria `pessoas` com `nome_completo NOT NULL`; registros com valor nulo ou vazio recebem placeholder `NOME NÃO INFORMADO` (ETR-032 D-01).
- **Migration 031** (`031_mensagem_fila_agendamento_idx.sql`): índice parcial em `mensagem_fila(json_extract(template_params, '$.agendamento_id'))` para evitar full scan em `cancelar_mensagens_agendamento` (ETR-032 R-04).

### Alterado

- **CSS modularizado**: arquivos `calendar.css`, `forms.css`, `layout.css`, `tables.css` e `tokens.css` complementados por novos módulos `auth.css`, `components.css`, `dashboard.css`, `dropzone.css`, `importacao.css`, `mensageria.css`, `sidebar.css` e `utilities.css` — sem alteração de contrato visual público.

---

## [1.9.0] — 2026-06-16

### Adicionado

- **Gestão de fila de mensagens** (`/mensageria/fila`): lista paginada com busca por texto, filtro de status e intervalo de datas; formulário de nova mensagem com seleção de tipo (texto/template/mídia), número de destino e agendamento; tela de detalhes com histórico de tentativas.
- **Cancelar e reagendar mensagem**: endpoints `POST /mensageria/fila/{id}/cancelar` e `POST /mensageria/fila/{id}/reagendar` com validações de estado no novo serviço `app/services/mensageria.py`.
- **Reabrir prontuário assinado**: `POST /prontuarios/{id}/reabrir` desfaz assinatura durante atendimento em andamento, permitindo edição.
- **Reabrir agendamento concluído**: `POST /atendimento/{id}/reabrir` retorna o agendamento ao status `em_atendimento` e limpa assinaturas de todos os prontuários vinculados.
- **Migration 029** (`029_mensagem_fila_constraints.sql`): recria `mensagem_fila` com `CHECK` constraints em `tentativas`, `max_tentativas`, `status` e `tipo`; adiciona coluna `cancelado_em` para rastreio de cancelamentos.
- **Suite de testes de routers de mensageria** (`tests/routers/test_mensageria.py`).

### Corrigido

- **Validação obrigatória em pessoas**: `criar_pessoa_standalone()` e `atualizar_pessoa_standalone()` agora exigem `nome_completo`, `data_nascimento` e `sexo` — erros retornam 422 em vez de falha silenciosa no banco.
- **Campo `estado` normalizado no endereço**: antes ignorado na normalização, agora tratado como os demais campos opcionais (trim/None).
- **Dupla ativação de paciente**: `reativar_paciente()` lança `ValueError` se o paciente já estiver ativo.
- **Rollback em `POST /prontuarios/{id}/editar`**: exceção durante `atualizar_conteudo()` agora executa `conn.rollback()` explicitamente.
- **Validação de título em modelos de prontuário**: `criar_modelo()` e `atualizar_modelo()` rejeitam título vazio com `ValueError`.
- **`toggle_ativo` de serviços e calendário**: lógica de transação movida para a camada de service com rollback explícito; routers delegam e capturam `ValueError` para resposta 404.

---

## [1.8.1] — 2026-06-15

### Corrigido

- **Autenticação ausente nos endpoints WhatsApp**: `GET /whatsapp/status`, `/fila`, `/optin/{id}`, `POST /fila`, `/fila/{id}/cancelar`, `/optin/{id}`, `/optout/{id}`, `/templates/sincronizar` e `GET /whatsapp/config` agora exigem sessão autenticada via `get_current_user`. Endpoints de webhook (`GET/POST /whatsapp/webhook`) permanecem públicos, como exige a Meta.
- **Rollback ausente em `calendario.criar_evento` e `calendario.atualizar`**: exceções durante `BEGIN IMMEDIATE` deixavam a conexão em estado sujo; adicionado bloco `try/except` com `conn.rollback()` explícito.
- **Rollback ausente em `prontuarios.criar` e `prontuarios.remover`**: mesma correção aplicada ao service de prontuários.

### Adicionado

- **Suite de testes de repositórios** (`tests/repositories/`): cobertura de agendamentos, atendimento, calendário, documentos, identity, mensageria, pessoas, pessoas jurídicas, prontuários e serviços.
- **Suite de testes de services** (`tests/services/`): cobertura de atendimento, calendário, documentos, identity, pessoas, pessoas jurídicas, prontuários e importação de serviços.
- **Suite de testes de routers** (`tests/routers/`): testes de API geral, atendimento, calendário, documentos, identity, pacientes, pessoas, prontuários e serviços.
- **Suite de testes WhatsApp** (`tests/whatsapp/test_dispatcher.py`): cobertura do worker assíncrono de fila.
- **Testes de autenticação WhatsApp** (`tests/routers/test_whatsapp.py`): verifica que todos os endpoints de gestão redirecionam usuários anônimos e que os webhooks permanecem públicos.

---

## [1.8.0] — 2026-06-15

### Adicionado

- **Prontuários múltiplos por agendamento**: removida restrição `UNIQUE` em `prontuarios.agendamento_id`, permitindo N prontuários por consulta (migration 027).
- **Assinar prontuário**: nova tela e endpoints `GET/POST /prontuarios/{id}/assinar` para registro de assinatura eletrônica.
- **Remover prontuário**: novo endpoint `POST /prontuarios/{id}/remover`.
- **Gateway de prontuário por agendamento**: `GET /prontuarios/agendamento/{agendamento_id}` redireciona para o prontuário ativo ou inicia criação.
- **Busca e ativação de modelos** (prontuários e documentos): endpoints `GET /modelos/buscar`, `GET /modelos/buscar-lista`, `POST /modelos/{id}/toggle` e `GET /modelos/{id}/conteudo` para seleção e gestão dinâmica de modelos via HTMX.
- **Repositório de mensageria** (`app/repositories/mensageria.py`): funções de consulta e manipulação da fila de mensagens WhatsApp separadas do router.
- **Migration 028** (`028_indexes_e_constraints.sql`): índices de FK ausentes em `agendamento_servicos` e `agendamento_anexos`, e índices únicos parciais — ETR-026 Wave 2.

### Alterado

- **Rotas de modelos reestruturadas**: criação e listagem unificadas em `GET/POST /modelos/novo` (prontuários e documentos) — padrão consistente com demais domínios.
- **Partials HTMX extraídos**: listas e linhas de tabela de atendimento, documentos e prontuários movidos para `templates/partials/` — reduz recarregamentos de página em operações de lista.

---

## [1.7.0] — 2026-06-13

### Adicionado

- **Ação "Marcar como Concluído" em `em_espera` e `em_atendimento`**: paciente pode ter o agendamento encerrado diretamente sem percorrer o fluxo completo; botão disponível nos dois status.
- **Edição de compromisso no status `agendado`**: botão "Editar" adicionado ao menu de ações de compromissos agendados.
- **Handler global de exceções 500**: erros não tratados retornam `{"erro": "Erro interno do servidor"}` em vez de expor stack trace.
- **Cache busting de assets estáticos**: variável `_sv` (timestamp de boot) injetada globalmente nos templates Jinja2, forçando revalidação de CSS/JS após deploys.
- **Migration 026** (`026_invariantes_e_fk_check.sql`): documenta invariantes de schema e executa validação retroativa de integridade referencial (FK check pós-migrations 016, 018 e 024).

### Corrigido

- **Transições de status de compromissos**: compromissos usam tabela de transições própria (`agendado → concluido` direto); antes seguiam a mesma tabela dos atendimentos, bloqueando transições válidas.
- **`transicionar_status()` com `BEGIN IMMEDIATE`**: função envolta em transação com rollback explícito em caso de erro — estado do banco garantidamente consistente.
- **Slots disponíveis com data malformada**: formato `YYYY-MM-DD` verificado por regex antes de consultar o banco; antes, datas inválidas propagavam diretamente ao SQL.
- **Edição de agendamento com horário omitido**: `data_hora_inicio`/`data_hora_fim` preservados do registro existente quando não fornecidos no payload — evitava erro de comparação com `None`.

### Alterado

- **Restrição de data passada removida**: criação, remarcação e movimentação de agendamentos para datas/horas passadas agora são permitidas.
- **Fluxo de transições de compromisso separado do de atendimento**: `em_espera → em_atendimento` e demais transições de atendimento não se aplicam a compromissos.

---

## [1.6.0] — 2026-06-12

### Adicionado

- **Pré-seleção de paciente no formulário de agendamento**: o botão "Agendar" na tela de detalhes do paciente pré-preenche o campo de paciente via query param `paciente_id`.
- **Permissões calculadas por agendamento**: `calcular_permissoes()` determina quais ações (editar, cancelar, alterar status) são permitidas conforme o status e o horário do agendamento; formulário de edição e tela de detalhes ocultam controles bloqueados.
- **`pessoas.email` nullable**: campos de e-mail em branco são convertidos para NULL no banco; string vazia era aceita mas semanticamente inválida (migration 024).
- **Índices de performance** (migrations 023 e 025): `agendamentos(paciente_id)`, `agendamentos(tipo, paciente_id)`, `mensagem_fila(status, agendado_para)` e índice parcial `pessoas(email) WHERE email IS NOT NULL`.
- **Filtros Jinja2 centralizados**: novo módulo `jinja_filters.py` garante que todos os routers e partials HTMX compartilhem os mesmos filtros de formatação.
- **`fmt_dt()`**: filtro de data+hora (`DD/MM/AAAA HH:MM`) disponível em todos os templates.
- Favicon adicionado ao sistema.

### Corrigido

- **Relatório de atendimentos**: exclui agendamentos do tipo `compromisso` — somente `tipo=atendimento` com `status=concluido` são contabilizados.
- **Ownership de agendamentos**: rotas de detalhes, edição, atualização de status e mover retornam 404 para agendamentos de outros usuários.
- **Autocomplete de pacientes**: exige ≥ 2 caracteres antes de consultar o banco; CPF exibido formatado (`XXX.XXX.XXX-XX`).
- **Foco pós-salvar**: após criar ou mover agendamento, o calendário reabre na semana correta com destaque no card via `focus=ag-{id}`.
- **Atualização de status**: redireciona para o calendário (303) em vez de retornar JSON, mantendo o fluxo POST-Redirect-GET.

### Alterado

- **Calendário de atendimentos**: ajuste nos intervalos de horário exibidos e na navegação entre agendamentos (cálculo de `dia_semana` corrigido para isoweekday).

---

## [1.5.0] — 2026-06-11

### Adicionado

- **Importação de serviços via CSV**: tela em `/servicos/importar` com fluxo em duas etapas — preview com contagem de novos/atualizados e lista de erros, seguido de confirmação; detecta encoding Latin-1 (instrução de reexportação), protege contra CSV injection e rejeita arquivos acima de 2 MB.
- **Busca persistente com retorno de paginação**: formulários de edição de pacientes, pessoas, serviços, calendário e atendimentos preservam a página e o termo de busca de origem, retornando ao registro correto após salvar.

### Alterado

- **Dropzone drag-and-drop para logomarca**: upload nas telas de perfil PF e PJ substituído por área de arrastar-e-soltar com preview do nome do arquivo selecionado.
- **Alertas de sucesso com auto-dismiss**: notificações `alert-success` fecham automaticamente após 2 s; todos os alertas recebem botão de fechar (×) gerado dinamicamente, sem necessidade de `data-dismiss` manual no HTML.
- **Aviso de segurança para `ADMIN_SECRET` não configurado**: `dependencies.py` emite `logging.warning` visível no log do servidor em vez de silêncio ao usar o segredo padrão inseguro.

---

## [1.4.0] — 2026-06-10

### Adicionado

- **Módulo Pessoa Jurídica**: cadastro de dados empresariais vinculados ao usuário — CNPJ, nome fantasia, endereço completo e logomarca; acessível em `/identity/pj` (migrations 021 e 022).
- **Cabeçalho dinâmico em documentos**: campo `fonte_cabecalho` em `documento_modelos` permite selecionar origem do cabeçalho — dados de PJ (nome fantasia, CNPJ, endereço, logomarca), PF (nome, CPF, contato) ou automático.
- **Upload de logomarca**: imagem da clínica/consultório pode ser enviada no painel de configurações e é incorporada ao cabeçalho de documentos impressos.
- **Máscara CNPJ**: formatação automática `XX.XXX.XXX/XXXX-XX` em campos de formulário via `data-mask-cnpj`; `fmt_cnpj()` adicionado a `utils.py`.
- **Campos uppercase automático**: inputs marcados com `data-uppercase` convertem a entrada para maiúsculas em tempo real.
- **`GET /api/ping`**: endpoint de health check sem autenticação.

### Corrigido

- **Agendamento no passado**: `services/atendimento.py` rejeita criação de agendamentos com `data_hora_inicio ≤ datetime.now()`.
- **Loop infinito em `_calcular_agendado_para_lembrete()`**: `while True` sem limite substituído por `for _ in range(30)` com fallback para D-1 às 12h caso nenhum dia útil seja encontrado.
- **TOCTOU em `agendar()`**: verificação de conflito e horário envolta em `BEGIN IMMEDIATE` para eliminar corrida entre leitura e escrita.
- **Endpoints `/mensageria/*` sem autenticação**: todas as rotas do router `mensageria` passaram a exigir `get_current_user`.

### Alterado

- **`QUION_SYNC_MODE` default alterado para `"local"`** (`app/settings.py`): instalações sem `.env` explícito usam modo local por padrão; sincronização OneDrive descontinuada.
- **Settings `QUION_HEARTBEAT_INTERVAL` e `QUION_LOCK_TTL_MINUTES` removidas**: valores fixados como constantes em `sync/heartbeat.py` (60 s) e `sync/recovery.py` (300 s).

---

## [1.3.0] — 2026-06-10

### Adicionado

- **PWA — camada offline**: Service Worker (`/sw.js`) com estratégia cache-first para assets estáticos e network-first para páginas HTML; fallback offline servido em `/offline`.
- **PWA — cache IndexedDB**: `offline-cache.js` sincroniza agenda do dia e lista de pacientes (até 500) em IndexedDB a cada 5 minutos e a cada reconexão; dados ficam disponíveis para leitura sem conectividade.
- **PWA — manifest**: `manifest.webmanifest` com `start_url: /atendimento`, `display: standalone`; app instalável em desktop e mobile.
- **API JSON para cache offline**: endpoints `GET /api/agenda-hoje` e `GET /api/pacientes` para alimentar o cache IndexedDB.
- **Modo local (`QUION_SYNC_MODE=local`)**: banco em diretório configurável via `QUION_DATA_DIR`; ignora toda lógica OneDrive. Adequado para desenvolvimento e deploy em VPS.
- **Scripts de deploy VPS** (`deploy/`): `nginx.conf`, `qion.service` (systemd), `setup-vps.sh` (Ubuntu 22.04 + Python 3.12 + certbot), `backup.sh` (SQLite backup + rotação 30 dias).
- **`run-dev.bat`**: inicia servidor de desenvolvimento e abre browser automaticamente.

### Corrigido

- **Bypass do setup após limpeza do banco**: `get_current_user` validava apenas a assinatura do cookie sem verificar existência do usuário no banco; cookie antigo permitia acesso sem cadastro. Adicionada query `SELECT 1 FROM usuarios WHERE id = ? AND ativo = 1` antes de retornar o `usuario_id`.
- **WhatsApp — `Illegal header value b'Bearer '`**: tarefas assíncronas do WhatsApp (dispatcher, templates_sync, scheduler, purge) eram iniciadas mesmo sem token/phone configurados, causando requisições com `Authorization: Bearer ` vazio. Agora iniciam apenas quando `QUION_WAPP_TOKEN` e `QUION_WAPP_PHONE_ID` estão definidos.
- **Normalização de e-mail**: `buscar_usuario_por_email` e todas as operações de escrita em `usuarios` e `pessoas` aplicam `.strip().lower()` antes de persistir ou comparar.
- **Normalização de campos de endereço**: `nome_completo`, `logradouro`, `bairro` e `cidade` normalizados para maiúsculas + trim; `cep`, `numero` e `complemento` recebem trim.

### Alterado

- **Cookies de sessão**: flag `secure` condicional via `QUION_SECURE_COOKIES` (padrão `false` para HTTP local; `true` em produção HTTPS).
- **Formulário de setup**: seção "Conta OneDrive" removida (inoperante em `sync_mode=local`).

---

## [1.2.2] — 2026-06-09

### Corrigido

- `launcher.py`: quando outra máquina mantinha um lock ativo, o bootstrap subia corretamente o mini-app de resolução de conflito na porta 8000, mas o launcher abria `/atendimento` em vez de `/identity/conflito-sessao`, resultando em `{"detail":"Not Found"}`. Adicionada `_conflito_ativo()` que proba o endpoint do mini-app; `_aguardar_pronto()`, `_abrir_qion()` e `_monitorar()` agora detectam o estado de conflito, abrem o browser na URL correta e refletem o ícone vermelho "Conflito de sessão" na bandeja.

---

## [1.2.1] — 2026-06-09

### Corrigido

- `app/sync/recovery.py`: `is_lock_orphan()` verificava `psutil.pid_exists(pid)` para locks de outras máquinas — PIDs não são comparáveis entre hosts, o que fazia a função retornar `True` (órfão) sempre que o PID da máquina remota não existia localmente, destruindo o lock ativo e permitindo acesso simultâneo de múltiplas máquinas. A verificação de PID agora é restrita a locks da própria máquina; para locks externos, apenas o TTL do heartbeat é usado.
- `app/sync/lock_manager.py`: janela de verificação pós-escrita aumentada de 0,5 s para 3 s para permitir propagação do OneDrive antes da confirmação do lock; deadline total ampliado de 15 s para 60 s.
- `app/onedrive/conflict_scanner.py`: adicionados padrões `qion-*.db` e `lock-*.json` ao scanner de conflitos, cobrindo cópias geradas pelo OneDrive com sufixo de hostname (ex: `qion-AUGUSTO.db`) que o padrão anterior ("Cópia do Conflito") não detectava.
- `app/bootstrap.py`: `executar_bootstrap_fase2()` lia `app_version` como `"1.0.0"` hardcoded; agora lê de `version.txt`.

---

## [1.2.0] — 2026-06-09

### Adicionado

- **ETR-020 — Distribuição desktop**: launcher com bandeja do sistema (`launcher.py`, pystray + Pillow); wizard de primeiro uso em tkinter (3 passos: boas-vindas, detecção OneDrive, tipo de instalação); packaging PyInstaller (`QiON.spec`); installer Inno Setup sem UAC (`setup.iss`) instalando em `%LOCALAPPDATA%\QiON\`.
- **Auto-update via OneDrive**: `launcher.py` verifica `OneDrive\quion\updates\latest.txt` 15 s após iniciar; se versão superior detectada e installer presente, exibe diálogo Windows nativo e instala sem intervenção manual. Item "Verificar atualizações" adicionado ao menu do tray para checagem manual imediata.
- **`build.ps1`**: script de build único que encadeia PyInstaller → Inno Setup → publicação automática do installer e `latest.txt` em `OneDrive\quion\updates\`.
- **`version.txt`**: fonte canônica da versão instalada; incluída no bundle PyInstaller.
- **Badge de ambiente em Configurações**: card "Dados da conta" exibe badge amarelo `Ambiente de Desenvolvimento` quando o sistema roda em modo desenvolvimento (não-frozen). Ausente em produção.
- **Agendamentos — listagem com dashboard**: módulo de listagem de agendamentos com contagens por status no dashboard.
- **Agendamentos — tipo**: campo `tipo` discriminando `atendimento` e `compromisso`.
- **Agendamentos — preenchimento automático de `data_hora_fim`**: calculado a partir da duração configurada para o dia da semana.
- **Agendamentos — cadastro rápido de paciente**: modal inline no formulário de agendamento sem sair da tela.
- **Serviços — flag `exibir_agendamento`**: filtra serviços exibidos na agenda.
- **Paginação server-side**: implementada em todas as listagens com redesign visual (ícones FA, contagem de registros, botões circulares).
- **Modal padrão do sistema**: substitui `confirm()` e `alert()` nativos do browser em todo o frontend.

### Alterado

- `app/routers/identity.py`: passa `modo_dev` ao template de configurações.
- `app/templates/identity/configuracoes.html`: badge DEV condicional.
- `launcher.py`: importa `ctypes`; adiciona `_versao_tuple`, `_verificar_atualizacao`; thread de auto-update e item de menu.
- `QiON.spec`: inclui `version.txt` no bundle (`datas`).

### Corrigido

- `app/sync/lock_manager.py`: `escrever_lock()` usava `tmp.rename()` → substituído por `tmp.replace()` (evita `WinError 183` no Windows).
- `launcher.py`: delegação de venv usava `sys.executable` (base Python) → corrigido para `.venv/Scripts/pythonw.exe`; adicionados `stdout/stderr=DEVNULL`; `_sair()` agora chama `liberar_lock()` antes de `icon.stop()`.

---

## [1.1.0] — 2026-06-07

### Adicionado

- **Migration 015** (`015_calendario_tipos.sql`): coluna `tipo` (`PONTUAL` / `FIXO` / `MOVEL`) e coluna `padrao` na tabela `calendario`, habilitando suporte a feriados fixos anuais e feriados móveis baseados na Páscoa.
- **Tipos de recorrência no calendário**: schema Pydantic atualizado para validar e serializar `tipo` e `padrao`; service e repository expandidos para persistir e consultar eventos recorrentes.
- **Partials HTMX** para `calendario` e `servicos`: templates `_linha.html` e `partials/*/lista.html` para atualizações parciais de listas sem recarregamento de página.
- **README.md**: documentação técnica inicial do projeto com stack, arquitetura, migrations, instruções de execução, variáveis de ambiente e links para documentação completa.

### Alterado

- `app/routers/calendario.py`: novos endpoints para gerenciar tipos de recorrência e atualização parcial via HTMX.
- `app/routers/servicos.py`: endpoint de listagem refatorado para servir partial HTMX.
- `app/repositories/calendario.py`: queries expandidas para filtrar e listar por `tipo`; suporte a `padrao` em inserção e atualização.
- `app/repositories/servicos.py`: ajuste de queries para compatibilidade com partial de listagem.
- `app/services/calendario.py`: lógica de negócio para expansão de feriados fixos e móveis no horizonte de agendamento.
- `app/templates/calendario/index.html`: integração com partial HTMX para listagem dinâmica.
- `app/templates/calendario/form.html`: campos de seleção de `tipo` e `padrao` adicionados ao formulário.
- `app/templates/servicos/index.html`: integração com partial HTMX para listagem dinâmica.
- `docs/especificacao_sistema.md`: tabela de migrations atualizada (001–015), versão e data atualizadas para 1.1.0 / 07 de junho de 2026.
- `docs/stack_tecnologias.md`, `docs/dominios_negocio.md`: versão e data atualizadas para 1.1.0.
- `app/main.py`: versão da API FastAPI atualizada para `1.1.0`.

### Corrigido

- `tests/routers/test_servicos.py`: ajuste de fixture para compatibilidade com nova estrutura de resposta parcial.

---

## [1.0.0] — 2026-06-04

### Adicionado

- Código-fonte completo da aplicação QiON (commit inicial de todas as camadas: routers, services, repositories, schemas, migrations 001–014, templates, static, whatsapp, sync, onedrive).
- Integração Meta WhatsApp Business API: dispatcher assíncrono, rate limiter, retry com backoff exponencial, webhook handler com HMAC-SHA256, opt-in LGPD, criptografia Fernet, log de auditoria imutável, Cloudflare Tunnel.
- Sincronização OneDrive local-first: lock distribuído via `lock.json`, heartbeat a 60s, network monitor, recovery automático de locks órfãos, detecção de conflitos, force download de arquivos online-only.
- Bootstrap seguro de 6 passos executado antes do servidor subir.
- Módulo `pessoas/pacientes` separado com router próprio em `/pacientes`.
- Guard de instância única em `start.py` com abertura automática do browser.
- `iniciar.bat` — wrapper Windows para carregamento automático de `.env`.
