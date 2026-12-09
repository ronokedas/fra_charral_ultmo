# Charral — sistema de operação do dólar

Página única de operação do dólar futuro/índice dólar, sem gráfico de
velas:

- Card de viés comprado/vendido por confluências intermercado
  (score −100 vendido .. +100 comprado), com destaque Europa × USD/MXN.
- Parâmetros diários do indicador Charral Frajola (Profit Pro), fixos:
  base coletada às 20h de dia útil para o próximo pregão e DXY0855 real
  às 08:55 BRT; antes disso, DXY do último pregão com contagem regressiva
  e níveis provisórios.
- Níveis do indicador (Máxima, Abertura, Preço Justo, Mínima) com preço
  WDO estimado, alerta de aproximação e de toque por voz no navegador.
- Agenda econômica Tier A com alerta 15 e 5 minutos antes.
- Registro de toques com resultado 5/15/30 min e linha do score do dia.
- Alertas para WhatsApp (toque, aproximação, notícia, pré-abertura),
  com destino configurável na aba Configurações.

O sistema só avisa o toque no nível — gatilho de entrada é no Profit Pro.
Viés é leitura de probabilidade, não garantia.

## Subir local

```bash
cp .env.example .env   # preencha API/destino do WhatsApp se for usar
docker compose up -d --build
```

Acesse http://127.0.0.1:8091/ (bind só em localhost).

## Configuração (.env, nunca commitar)

- `WHATSAPP_API_URL`: endpoint que recebe `{"number", "message"}`.
- `WHATSAPP_DESTINATION`: destino inicial (número ou ID de grupo).
- `CHARRAL_ADMIN_USER` / `CHARRAL_ADMIN_PASSWORD`: login da aba de
  configurações. O painel é público; sem senha definida, a aba fica
  bloqueada. A API de envio do WhatsApp também pode ser alterada na aba.

Dados persistentes (parâmetros fixos, configurações, toques, log do
score) ficam no volume Docker `sischarral-data`.

Definições de coleta (Alexandre Charral, conferidas em 08/12/2026):
extremos do pregão anterior são máxima/mínima do **mini dólar (WDO)**,
não do dólar cheio — Mesa do Dólar com `contrato=WDO`, fallback brapi
WDO; DXY0855 é o **fechamento exato da vela de 5 min que fecha às
08:55 BRT** (iniciada 08:50), em % vs fechamento anterior — Yahoo
`DX-Y.NYB` com trava de vela exata (Investing.com bloqueia coleta
automatizada com 403 Cloudflare; o delay do Yahoo atrasa a publicação,
não muda o fechamento). A partir das 08:55 BRT o coletor tenta a cada
30s até a vela exata aparecer (pedido 09/12/2026: no máximo 1 min
entre tentativas); sem a vela exata, espera — nunca pega a anterior.

Fontes gratuitas (Yahoo/yfinance, AwesomeAPI, BCB, Mesa do Dólar) não
são feed de execução — o painel mostra idade dos dados e falha de coleta
em vez de fingir dado vivo. Pesos do score são hipótese inicial a
calibrar com o log.

Agenda do dia e juros Brasil (08/12/2026): agenda Forex Factory
(faireconomy) USD/BRL alto+médio relevante, estrelas ★★★/★★/★,
base do dia logo cedo, viés por evento com ícone ▲ verde compra
dólar / ▼ vermelho venda / ◆ âmbar depende — sem dado divulgado
ou fala de banco central, sempre "depende" com a regra (acima do
forecast tende a...); seta só vira após actual vs forecast.
Juros Brasil em destaque: Selic meta BCB SGS 432, CDI anualizado
SGS 12, Focus Olinda (Selic próxima reunião, IPCA e câmbio do ano).
Destaque é contexto/carry, não entra no score (sem calibração).
