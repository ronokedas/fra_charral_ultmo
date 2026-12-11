# Charral ? terminal de opera??o e an?lise do d?lar

Terminal web CHARRAL para leitura do d?lar futuro e do contexto intermercado,
com gr?fico intraday, n?veis, agenda econ?mica e hist?rico de eventos.

- Vi?s comprado/vendido por conflu?ncias intermercado (score ?100 vendido ..
  +100 comprado), com destaque Europa ? USD/MXN.
- Par?metros di?rios congelados por preg?o: base ?s 20h em dia ?til e DXY0855
  somente ap?s valida??o da vela exata das 08:50?08:55 BRT.
- N?veis de refer?ncia, pre?o estimado e alertas de aproxima??o/toque por voz;
  alertas de pre?o s? operam quando as fontes e o pre?o passam na valida??o.
- Gr?fico intraday com timeframes, zoom, pan, crosshair e OHLC.
- Agenda econ?mica Tier A com alertas 15 e 5 minutos antes, quando o hor?rio
  do evento ? exato.
- Registro de toques com resultado 5/15/30 min e hist?rico do score.
- Alertas para WhatsApp (toque, aproxima??o, not?cia, pr?-abertura),
  com destino configur?vel na aba Configura??es.

O CHARRAL ? um painel de an?lise e alertas: n?o envia ordens de negocia??o.
Dados ausentes, atrasados ou divergentes permanecem indispon?veis; n?veis e
alertas dependentes deles s?o bloqueados. Vi?s ? leitura de probabilidade,
n?o garantia.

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

Definições de coleta (fontes públicas/gratuitas e validações):
- DOLAnterior: Mesa do Dólar API pública, contrato DOL cheio; só aceita último negócio do contrato e pregão de referência corretos após a publicação pós-fechamento. Nunca usa WDO nem preço de ajuste.
- Extremos: máxima/mínima do mini dólar WDO, Mesa do Dólar com contrato WDO; fallback brapi histórico WDO.
- Spot ao vivo: tick USDBRL da Biquote com validação de idade; Yahoo BRL=X é fallback sujeito a frescor e rate-limit.
- USDComercial: candle M5 USDBRL da Biquote, janela exata 16:55–17:00 BRT, validado contra a mesma vela do Yahoo BRL=X (diferença máxima de 5 pontos). PTAX BCB é referência separada, não substitui o fechamento spot.
- DXY0855: candle M5 DXY da Biquote, janela 08:50–08:55 BRT; exige a mesma vela no Yahoo DX-Y.NYB e rejeita divergência acima de 0.03 ponto. A variação usa o fechamento diário anterior do mesmo feed Biquote.
- TaxaDI: SGS 12 do BCB (taxa diária) anualizada em base 252 sem arredondamento; SGS 4389 confere a taxa oficial publicada. O valor exibido preserva seis casas decimais.
- Agenda Tier A: API pública Biquote Calendar; alertas T-15 só para eventos com horário exato.
- Sem candle exato, dado atrasado, fonte divergente ou falha de validação, o parâmetro não é congelado como final.
- A matriz completa, termos e critérios de implantação estão em FONTES-DADOS.md.

Fontes de mercado sao dados de referencia, nao feed de execucao. O painel registra fonte, horario e falhas em vez de simular dado vivo.

Agenda do dia e juros Brasil: agenda Biquote Calendar (API pública gratuita)
USD/BRL alto+médio relevante, estrelas ★★★/★★/★,
base do dia logo cedo, viés por evento com ícone ▲ verde compra
dólar / ▼ vermelho venda / ◆ âmbar depende — sem dado divulgado
ou fala de banco central, sempre "depende" com a regra (acima do
forecast tende a...); seta só vira após actual vs forecast.
Juros Brasil em destaque: Selic meta BCB SGS 432, CDI anualizado
SGS 12, Focus Olinda (Selic próxima reunião, IPCA e câmbio do ano).
Destaque é contexto/carry, não entra no score (sem calibração).
