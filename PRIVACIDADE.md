# Política de privacidade

Versão de 19/12/2026

## 1. Em uma frase

Seus dados ficam no seu computador. O projeto Carteirada não recebe nada: não existe cadastro, conta, servidor do projeto, telemetria nem anúncio.

## 2. O que fica no seu computador

- **Sua carteira:** ativos, compras e vendas, extrato importado da B3, proventos, metas, alertas e configurações, no arquivo `data/carteirada.db`.
- **Histórico da bolsa:** dados públicos de pregões, proventos e balanços, em `data/bolsa.db`. Não é dado seu.
- **Chaves e senhas** (IA, e-mail): no cofre do sistema (Keychain, no macOS). Onde não há cofre, ficam só na memória enquanto o app está aberto. Nunca são gravadas no banco.
- **WhatsApp**, se você ligar: a sessão e a lista de conversas ficam na pasta `sessao` da ponte do WhatsApp.
- **Navegador:** preferências de tela (tema, menu, meta em uso), guardadas no próprio navegador.

## 3. O que sai do seu computador

**Sempre que o app busca dados públicos.** Ele pede cotações, balanços, proventos e notícias direto às fontes (B3, CVM, Banco Central, Yahoo Finance, Fundamentus, TradingView, Binance, brapi, FRED, AwesomeAPI e portais de notícia). Como em qualquer acesso a um site, a fonte vê o endereço IP da sua conexão e quais ativos foram consultados. Não vão quantidades, valores nem o seu nome.

**Fotos das notícias.** São carregadas pelo navegador direto do portal que publicou a notícia.

**Só se você ligar:**

- **IA:** a sua pergunta e os números da carteira que entram na análise vão para o provedor que você escolheu. Ele trata esses dados pela política dele.
- **WhatsApp:** as mensagens passam pelo WhatsApp.
- **E-mail:** os avisos passam pelo provedor de e-mail que você configurou.
- **Robôs e API:** o robô que tiver a sua chave lê a carteira e, se você permitir, lança compra e venda.

**Só quando você clica.** Links para o X, para os sites do autor e para o Pix abrem esses serviços, que têm as próprias políticas.

## 4. O que o projeto recebe

Nada. O autor não sabe que você instalou o programa, não vê a sua carteira e não tem como ver.

## 5. Rede local

Por padrão só o seu computador acessa o app. Se você abrir o modo de rede local, qualquer aparelho na mesma rede vê e altera tudo, porque o app não tem senha. Use só em rede de confiança.

## 6. Como apagar

- Apagar a pasta `data/` apaga a carteira e o histórico.
- As chaves e senhas saem pela mesma tela onde você ligou cada serviço (Conexões ou Alertas), ou direto no cofre do sistema.
- Desligar o WhatsApp no app encerra a sessão; apagar a pasta `sessao` remove o que ficou guardado.
- A chave dos robôs pode ser desligada a qualquer momento, na mesma tela onde foi criada.

## 7. LGPD

O projeto não coleta, não recebe e não guarda dados pessoais seus, então não há tratamento de dados feito por ele. Os serviços que você ligar (IA, WhatsApp, e-mail) tratam os dados que recebem conforme as políticas deles.

## 8. Mudanças e contato

Esta política pode mudar a cada versão. Vale o texto que vem junto com o programa que você está usando. Contato: [@mongarde](https://x.com/mongarde) no X.
