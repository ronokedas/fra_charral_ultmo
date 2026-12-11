# Fontes de dados e critérios de aceitação — CHARRAL

Atualizado em 11/12/2026. Regra central: o CHARRAL não depende do Profit Pro nem de um computador ligado. Todos os coletores devem executar no servidor. Nenhum campo pode ser preenchido com um instrumento, conceito ou horário diferente do definido.

## Matriz de fontes

| Campo | Fonte primária pública/gratuita | Regra de aceitação | Estado observado em 11/12/2026 |
|---|---|---|---|
| DOLAnterior | Mesa do Dólar API pública, contrato DOL cheio (B3, atraso divulgado de 15 min) | Contrato DOL do vencimento esperado, último negócio no pregão de referência, leitura pós-fechamento; nunca WDO nem preço de ajuste | **Indisponível**: API HTTP 200, mas atualizado_em=2026-12-09T22:05:10Z; último negócio 09/12 18:29 BRT; OpenAPI da Mesa não oferece histórico de DOL. brapi documenta histórico DOL apenas no plano Pro; página histórica da B3 proíbe coleta automatizada. |
| Extremos anteriores | Mesa do Dólar (contrato=WDO) ou brapi histórico WDO | Máxima/mínima do WDO no pregão exato; WDO é correto somente para estes extremos | brapi tem histórico EOD WDO; Mesa pode ficar stale |
| USDComercial | Biquote USDBRL M5, candle fechado 16:55–17:00 BRT | Símbolo, data, timestamp exato, candle fechado e ticks positivos | **Validado** para 10/12: Biquote M5=5.78075 e Yahoo BRL=X na mesma vela=5.77970 (diferença 1,05 pontos); endpoint de tick ao vivo ainda respondeu HTTP 404 e não é usado para congelar o fechamento |
| PTAX | Banco Central do Brasil — API Olinda | Referência oficial separada; nunca substitui o fechamento spot de 17h | API pública gratuita; disponível como referência separada |
| TaxaDI | BCB SGS 12 (CDI diário), validada contra SGS 4389 (anual) | Mesma data nas duas séries; anualização base 252 conferida | API pública gratuita; HTTP 200 nas duas séries |
| DiasDI | Calendário interno de dias úteis B3 | Cálculo determinístico, sem fonte de cotação | Local |
| DXY0855 | Biquote DXY M5; Yahoo DX-Y.NYB para conferência independente da mesma vela | Candle fechado 08:50–08:55 BRT e fechamento anterior; sem vela ou divergência, não congela | Biquote DXY OHLC respondeu HTTP 200; Yahoo DX-Y.NYB respondeu HTTP 200 nesta verificação |
| Viés intermercado | Yahoo Finance/yfinance para os tickers do painel | Frescor por timestamp; cotação ausente/atrasada não pontua | Fonte pública sem chave, mas endpoint não oficial e sujeito a rate-limit |
| Agenda Tier A | Biquote Calendar API | Eventos USD/BRL, impacto high/medium, horário exato para alertas T-15 | API pública gratuita; migrada para o endpoint documentado |
| Juros e Focus Brasil | BCB SGS 432/12 e Olinda Expectativas | Data de referência e campos publicados; ausência permanece vazia | APIs públicas gratuitas |

## Regras de integridade

- DOL cheio e mini WDO são contratos diferentes. O fechamento/ajuste de WDO nunca preenche DOLAnterior.
- Ajuste diário não é último negócio/fechamento. Não misturar os conceitos.
- PTAX não é cotação spot de 17h. Ela aparece como referência separada e não preenche USDComercial.
- O DXY do Biquote é um feed indicativo do índice; não deve ser apresentado como cotação oficial ICE. A conferência Yahoo deve ser da mesma vela, não de candle aproximado.
- timeMode diferente de exact não pode gerar alerta cronometrado.
- APIs podem responder HTTP 200 com dados antigos ou sem negócio. Validar timestamp e payload, não apenas status HTTP.
- Cotação B3 com último negócio de outro pregão ou idade acima de 25 min recebe stale=true; preço de referência é ocultado na interface, confiavel=false e alertas de preço ficam suspensos.
- Falha, stale, divergência ou ausência de dado significa null, fonte/motivo visível e níveis dependentes bloqueados.
- Nunca raspar automaticamente a página de boletins da B3: a página proíbe coleta automatizada. Consumir somente APIs públicas documentadas e respeitar seus termos/limites.

## Termos e limites verificados

- BCB: dados abertos e APIs públicas sem chave para PTAX, SGS e Expectativas.
- Biquote: API sem chave/conta; termos permitem uso em produtos próprios, armazenamento e análises derivadas, mas proíbem revenda/redistribuição do feed bruto. Não apresentar CFD/indicativo como índice oficial.
- Mesa do Dólar: API GET pública gratuita, sem chave, limite publicado de 60 requisições/minuto, exige atribuição e não garante disponibilidade ou exatidão.
- brapi: documentação informa que, sem token, os contratos futuros aceitos são WIN e WDO; histórico de DOL cheio exige plano/token. Não depender de serviço pago.
- Yahoo Finance: endpoint consultado publicamente, mas não é API oficial documentada para este projeto; pode limitar requisições. Usar como conferência/fallback somente com validação de timestamp.

## Gate de uso operacional no VPS

A publicacao para revisao visual/tecnica nao libera o CHARRAL para operacao de mercado. O gate operacional continua condicionado a:
1. DOLAnterior vindo de contrato cheio, com sessao de referencia identificada e cotacao valida; nao confundir ultimo preco com ajuste oficial.
2. USDComercial com candle spot exato 16:55-17:00 BRT confirmado por fonte independente na mesma vela; PTAX nao e substituto.
3. DXY0855 do pregao atual somente apos a vela exata 08:50-08:55 BRT e validacao independente.
4. Coletores executando no servidor com retentativa, persistencia, freshness checks e logs, sem depender do PC local.
5. VPS validado com o PC local desligado, sem perda de coleta ou persistencia.

Estado atual em 11/12/2026: DOLAnterior foi recuperado via cotacao publica B3 do contrato cheio DOLF27: `curPrc=5793.5` pontos, consulta capturada em 11/12 03:14 BRT, sessao 10/12 inferida porque o mercado estava fechado/pre-abertura. A API publica nao fornece timestamp individual do ultimo negocio; por isso o codigo so aceita esse fallback na janela fechada, com snapshot recente e cross-check de OHLC/ultimo entre DOLF27 e WDOF27. Para 10/12: DOL max/min 5804.5/5720.0; WDO max/min 5805.0/5719.5; diferencas max/min/ultimo 0.5/0.5/1.0 ponto. O WDO e apenas verificacao de coerencia da sessao; nunca fornece o valor de DOLAnterior. `5793.5` e ultimo preco publico do contrato cheio, nao ajuste/settlement oficial.

DXY do ultimo pregao: `+0.22%` (10/12), fechamento da vela exata 08:50-08:55 BRT do Yahoo DX-Y.NYB como valor principal; Biquote DXY valida a mesma vela como cross-check (diferenca 0.001). O fechamento diario anterior ainda vem do Biquote; o codigo calcula a variacao usando o close Yahoo. A vela de 11/12 ainda nao fechou e deve continuar provisoria ate 08:55. USDComercial: `5780.75` pontos, candle spot 10/12 16:55-17:00 validado; spot atual segue indisponivel. Assim, os niveis Frajola podem ser calculados como PROVISORIOS com DOL e DXY do ultimo pregao, mas preco WDO estimado e alertas dependentes de spot atual continuam bloqueados. Nunca usar WDO, PTAX, ajuste ou cotacao stale como substituto de DOL cheio.

### Fallback de cotacao publica B3 para DOL cheio

Endpoint: `https://cotacao.b3.com.br/mds/api/v1/instrumentQuotation/{contrato}`. O codigo consulta o contrato cheio vigente e o WDO vigente apenas para cross-check. Rejeita fora da janela de fechamento/pre-abertura, snapshot com mais de 5 minutos, volume zero, OHLC inconsistente, diferenca DOL/WDO acima de 1.5 ponto ou preco fora do tick de 0.5. `Msg.dtTm` e timestamp da consulta, nao timestamp do negocio; a sessao de referencia e inferida a partir da janela de mercado fechado e da coerencia dos dois contratos. Se qualquer condicao falhar, DOLAnterior permanece null e os niveis dependentes ficam bloqueados. A coleta automatizada do BDI PDF/hub historico da B3 continua proibida; o BDI so pode ser usado manualmente para auditoria.

### Grafico e agenda

O grafico apresenta velas estimadas a partir de Yahoo BRL=X + basis, nao negocios executados do WDO. O codigo filtra pontos fora do horario B3 (09:00-18:30) para nao desenhar cotacoes congeladas de pos-mercado; o timeframe Pregao, quando nao ha candles hoje, mostra a ultima sessao disponivel. As linhas MaxDol/MinDol/Preco Justo sao calculadas pelos parametros Frajola; WDO MAX/MIN D-1 sao referencias separadas do contrato mini.

A agenda combina eventos Brasil (Mesa/IBGE/BCB) e EUA (Biquote), agrupados por pais. Eventos sem horario exato aparecem na agenda, mas nao geram contagem regressiva nem alertas temporizados. Juros EUA exibem curva diaria oficial Treasury 2Y/5Y/10Y; Brasil exibe Selic/CDI e Focus. A serie SGS da Selic e limitada a data atual para rejeitar observacoes futuras.

## Histórico e replay

- A rotina histórica não pode preencher USDComercial com fechamento diário Yahoo: usa a mesma vela spot M5 16:55–17:00 BRT e validação cruzada Biquote/Yahoo; se a vela não existir, permanece indisponível.
- DXY0855 histórico só aceita a vela exata 08:50–08:55 BRT; não usa último preço aproximado em feriado ou fora da janela.
- DOLAnterior histórico permanece indisponível até existir fonte pública/gratuita licenciada para DOL cheio. Histórico WDO serve apenas para extremos do mini.


## Investigação adicional de fontes — 11/12/2026

- B3 BDI: o PDF oficial `BDI_03-4_20261209.pdf` foi baixado manualmente para conferência (HTTP 200; 7.039.160 bytes). Na página 89, a linha DOLF27 registra preço de fechamento 5.700,0000, ajuste 5.713,8680, última oferta de compra 5.698,5000 e última oferta de venda 5.703,5000. A cotação `preco=5.7035` da Mesa em 09/12 coincide com a última oferta de venda, não com o fechamento. Isso reforça a rejeição do campo Mesa para `DOLAnterior`.
- O PDF BDI de 10/12 retornou HTTP 500 no teste de 11/12 às 02:16 BRT; disponibilidade do boletim daquele pregão não confirmada naquele horário.
- A B3 declara expressamente que a coleta automatizada, inclusive por IA, é vedada nas páginas Hub de Dados Públicos e Pesquisa por Pregão. O BDI serve como conferência manual, não como coletor automatizado. UP2DATA exige contratação; não atende ao requisito gratuito.
- Spot Mesa `/api/v1/cotacao`: HTTP 200, mas após o fechamento retorna valor congelado de Coinbase. Para 10/12 retornou 5.768616 às 16:59 BRT; diverge em cerca de 11 pontos da vela exata já validada por Biquote/Yahoo (5.78075 / 5.77970). Não usar como USDComercial nem como validação independente.
- Biquote live tick `USDBRL`: HTTP 404. OHLC M5 respondeu, mas a última barra observada tinha `openTime=2026-12-11T00:05:00Z`, `isOpen=true`, `tickVolume=1`; às 02:18 BRT já estava cerca de 5h13 sem atualização. Rejeitada como spot ao vivo.
- Yahoo Finance `BRL=X` retornou HTTP 429 no teste atual. A validação histórica exata de 10/12 permanece registrada, mas a disponibilidade da fonte está limitada por rate-limit.
- Candidata spot adicional: `exchangerate.dev` respondeu HTTP 200 para USD/BRL com `source=live`, `effective_at=2026-12-11T05:02:59Z`, `stale=false`, `derived_symbols=[]`, `delayed_minutes=15`, taxa 5.77812. A própria documentação classifica a taxa como indicativa, não executável e não fonte oficial de registro; o plano gratuito exige atribuição visível para exibição. Não integrar ainda. Validar durante o pregão contra Biquote/Yahoo na mesma janela; não usar para congelar a vela 16:55–17:00.
- Decisão: nenhum código ou banco alterado nesta investigação. `DOLAnterior` permanece indisponível; `USDComercial` continua exigindo vela exata Biquote + conferência independente. Deploy VPS continua bloqueado.
- Próximo passo: durante o próximo pregão, testar `exchangerate.dev` na mesma janela de observação de Biquote/Yahoo e continuar procurando uma fonte pública, gratuita e autorizada para o último negócio/fechamento do DOL cheio. Não automatizar páginas B3 vedadas.


## Publicacao de revisao no VPS - 11/12/2026

A versao `85935f7` foi publicada em `https://charral.4dtech.com.br/` por autorizacao explicita do usuario para revisao visual/tecnica. O container `charral-app` esta healthy; `/health` e `/api/state` publicos respondem HTTP 200. A publicacao nao altera o gate de uso operacional: DOL cheio continua null, spot atual continua null e nao confiavel, DXY0855 ainda nao e final. Os bloqueios de niveis e alertas dependentes permanecem obrigatorios. Nao usar a versao publicada como sinal de operacao ate todos os criterios do gate acima passarem.
