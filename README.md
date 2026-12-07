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

Fontes gratuitas (Yahoo/yfinance, AwesomeAPI, BCB, Mesa do Dólar) não
são feed de execução — o painel mostra idade dos dados e falha de coleta
em vez de fingir dado vivo. Pesos do score são hipótese inicial a
calibrar com o log.
