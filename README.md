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

Definicoes de coleta (fontes e validacoes):
- Extremos: maxima/minima do mini dolar WDO, Mesa do Dolar com contrato WDO; fallback brapi.
- Spot ao vivo: tick USDBRL da Biquote com validacao de idade; Yahoo BRL=X e fallback com limite de frescor.
- USDComercial: candle M5 USDBRL da Biquote (Broker 1), janela 16:55-17:00 BRT; PTAX venda do BCB como conferencia e fallback explicitamente identificado.
- DXY0855: candle M5 DXY da Biquote (Broker 1), janela 08:50-08:55 BRT; exige a mesma vela no Yahoo DX-Y.NYB e rejeita divergencia acima de 0.03 ponto. A variacao usa o fechamento diario anterior do mesmo feed Biquote.
- TaxaDI: SGS 12 do BCB (taxa diaria) anualizada em base 252 sem arredondamento; SGS 4389 confere a taxa oficial publicada. O valor exibido preserva seis casas decimais.
- Sem candle exato, dado atrasado, fonte divergente ou falha de validacao, o DXY nao e congelado como final.

Fontes de mercado sao dados de referencia, nao feed de execucao. O painel registra fonte, horario e falhas em vez de simular dado vivo.

Agenda do dia e juros Brasil (08/12/2026): agenda Forex Factory
(faireconomy) USD/BRL alto+médio relevante, estrelas ★★★/★★/★,
base do dia logo cedo, viés por evento com ícone ▲ verde compra
dólar / ▼ vermelho venda / ◆ âmbar depende — sem dado divulgado
ou fala de banco central, sempre "depende" com a regra (acima do
forecast tende a...); seta só vira após actual vs forecast.
Juros Brasil em destaque: Selic meta BCB SGS 432, CDI anualizado
SGS 12, Focus Olinda (Selic próxima reunião, IPCA e câmbio do ano).
Destaque é contexto/carry, não entra no score (sem calibração).
