# Fontes de dados e critérios de aceitação — CHARRAL

Atualizado em 11/12/2026. Regra central: o CHARRAL não depende do Profit Pro nem de um computador ligado. Todos os coletores devem executar no servidor. Nenhum campo pode ser preenchido com um instrumento, conceito ou horário diferente do definido.

## Matriz de fontes

| Campo | Fonte primária / alternativa | Regra de aceitação | Estado observado em 11/12/2026 |
|---|---|---|---|
| DOLAnterior | brapi.dev Pro `/futures/list` + `/futures/quote` + `/futures/historical`; Mesa do Dólar como fallback estrito | Descobrir contratos DOL vigentes; escolher o mais líquido por `trades` (desempate `volume`); histórico deve conter `close` na data exata. `close` é último negócio; `settlement` é armazenado apenas como metadado separado. Nunca WDO nem ajuste. Sem plano/chave/dado exato: null. | Código publicado no VPS (commit 86dd913); aguarda chave BRAPI_API_KEY com entitlement Pro e teste real. |
| Extremos anteriores | Mesa do Dólar (contrato=WDO) ou brapi histórico WDO | Máxima/mínima do WDO no pregão exato; WDO é correto somente para estes extremos | brapi tem histórico EOD WDO; Mesa pode ficar stale |
| USDComercial | Biquote USDBRL M5, candle fechado 16:55–17:00 BRT | Símbolo, data, timestamp exato, candle fechado e ticks positivos | **Validado** para 10/12: Biquote M5=5.78075 e Yahoo BRL=X na mesma vela=5.77970 (diferença 1,05 pontos); endpoint de tick ao vivo ainda respondeu HTTP 404 e não é usado para congelar o fechamento |
| PTAX | Banco Central do Brasil — API Olinda | Referência oficial separada; nunca substitui o fechamento spot de 17h | API pública gratuita; disponível como referência separada |
| TaxaDI | BCB SGS 12 (CDI diário), validada contra SGS 4389 (anual) | Mesma data nas duas séries; anualização base 252 conferida | API pública gratuita; HTTP 200 nas duas séries |
| DiasDI | `expirationDate` do contrato DOL selecionado + calendário B3 | Contar pregões após a data operacional até o vencimento inclusive; feriados e dias sem sessão excluídos. Sem vencimento DOL validado: null. | Implementado no VPS; aguarda validação real da expiração retornada pela brapi Pro. |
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
- brapi: futuros são recurso do plano Pro; sem token, endpoints de futuros aceitam somente WIN/WDO. DOL cheio só é aceito quando o token autoriza o plano Pro. A integração não assume entitlement: HTTP 401/403 mantém DOL indisponível e não usa cache para mascarar falta de autorização.
- Yahoo Finance: endpoint consultado publicamente, mas não é API oficial documentada para este projeto; pode limitar requisições. Usar como conferência/fallback somente com validação de timestamp.

## Integração brapi.dev — implementação publicada

- `BRAPI_API_KEY` é lida somente do ambiente do processo; não é gravada em código, HTML, cache, logs ou Git. `.env` permanece ignorado pelo Git; `docker-compose.yml` injeta a variável no container.
- Cliente dedicado `brapi_client.py`: timeout de 15s; endpoints v2 documentados; cache JSON persistido em `/data/brapi_cache.json` com gravação atômica; TTL por endpoint; cache de contingência só é aceito após validação da data exata do pregão. HTTP 401/403 não usa cache; 429/5xx pode consultar cache, mas contrato/data/liquidez continuam sendo validados.
- Seleção DOL: lista paginada de contratos ainda vigentes; cotações do último pregão devem corresponder à data de referência; maior número de negócios (`trades`) define liquidez, desempate por volume e vencimento; histórico do contrato selecionado deve conter o dia exato e `close` válido em tick de 0,5. `settlement` é apenas metadado.
- `DiasDI`: pregões B3 entre o dia operacional seguinte e o `expirationDate` do DOL selecionado, incluindo o vencimento. Sem expiração verificada, não se estima prazo e os níveis dependentes ficam bloqueados.
- `TaxaDI` continua BCB SGS 12 (CDI diário) anualizado por capitalização composta em 252 dias e validado na mesma data contra SGS 4389 (CDI anualizado). Não confundir com Selic.
- `USDComercial` continua exigindo candle spot M5 exato 16:55–17:00 BRT e confirmação independente Yahoo da mesma vela. brapi `/currency` é PTAX e não substitui o spot comercial de 17h.
- `DXY0855` continua exigindo candle exato 08:50–08:55 BRT e cross-check independente; a atualização não pode ser finalizada antes do fechamento da vela.
- Calendário B3 2026 corrigido conforme publicação oficial: 24/12 e 31/12 sem sessão; 09/07 com pregão normal.
- Estado publicado em 11/12/2026: commit `86dd913` no VPS; container `charral-app` healthy; `compose.prod.yaml` injeta `BRAPI_API_KEY` no ambiente, mas a variável ainda está vazia no `.env` do VPS. Portanto, entitlement Pro e fechamento DOL real ainda não foram comprovados. DOLAnterior e DiasDI permanecem null e os níveis bloqueados até a chave válida ser configurada e a API confirmar contrato/data/close.

## Gate de uso operacional no VPS

A publicacao para revisao visual/tecnica nao libera o CHARRAL para operacao de mercado. O gate operacional continua condicionado a:
1. DOLAnterior vindo de contrato cheio, com sessao de referencia identificada e cotacao valida; nao confundir ultimo preco com ajuste oficial.
2. USDComercial com candle spot exato 16:55-17:00 BRT confirmado por fonte independente na mesma vela; PTAX nao e substituto.
3. DXY0855 do pregao atual somente apos a vela exata 08:50-08:55 BRT e validacao independente.
4. Coletores executando no servidor com retentativa, persistencia, freshness checks e logs, sem depender do PC local.
5. VPS validado com o PC local desligado, sem perda de coleta ou persistencia.

Estado atual em 11/12/2026: na VPS, `DOLAnterior=null` porque a Mesa retorna negocio stale de 09/12 e a API de cotacao instantanea B3 nao informa timestamp individual do ultimo negocio. O coletor rejeita ambas as respostas e nao usa WDO, PTAX ou ajuste como substitutos. A base local de homologacao tem 5799.50 para DOLF27 (10/12), confirmado manualmente por duas referencias historicas (Noticias Agricolas/B3 e ADVFN), congelado somente para a sessao 11/12. Dados locais nao sao enviados para a VPS; na producao, niveis dependentes permanecem bloqueados ate fonte valida ou entrada manual autenticada em Configuracoes.

DXY do ultimo pregao: `+0.22%` (10/12), fechamento da vela exata 08:50-08:55 BRT do Yahoo DX-Y.NYB como valor principal; Biquote DXY valida a mesma vela como cross-check (diferenca 0.001). O fechamento diario anterior ainda vem do Biquote; o codigo calcula a variacao usando o close Yahoo. A vela de 11/12 ainda nao fechou e deve continuar provisoria ate 08:55. USDComercial: `5780.75` pontos, candle spot 10/12 16:55-17:00 validado; spot atual segue indisponivel. Assim, os niveis Frajola podem ser calculados como PROVISORIOS com DOL e DXY do ultimo pregao, mas preco WDO estimado e alertas dependentes de spot atual continuam bloqueados. Nunca usar WDO, PTAX, ajuste ou cotacao stale como substituto de DOL cheio.

### Fechamento DOL anterior - validacao historica manual

Para a referencia 10/12/2026, contrato cheio DOLF27 (janeiro/2027), fechamento confirmado em 5.799,50 pontos. A pagina de cotacoes da Noticias Agricolas identifica a fonte como B3 e lista esse fechamento; a pagina historica ADVFN de DOLF27 tambem registra 5.799,50 no fechamento de 10/12 as 18:25. Referencias: https://www.noticiasagricolas.com.br/cotacoes/mercado-financeiro/dolar-b3 e https://br.advfn.com/bolsa-de-valores/bmf/DOLF27/historico. O valor foi congelado manualmente apenas para a sessao 11/12; nao e um coletor automatico.

A API de cotacao instantanea B3 (`instrumentQuotation`) nao fornece timestamp individual do ultimo negocio; por isso foi removida como fonte automatica de DOLAnterior. A Mesa do Dolar continua rejeitada quando o ultimo negocio e de outro pregao. Para datas futuras, se nao houver fonte publica autorizada que prove o fechamento do DOL cheio na sessao correta, manter DOLAnterior indisponivel e bloquear os niveis dependentes. WDO, ajuste, PTAX e cotacao parcial nunca substituem o DOL cheio. A coleta automatizada de paginas historicas/BDI da B3 continua vedada; o boletim pode ser consultado manualmente para auditoria.

### Grafico e agenda

O gráfico coleta velas fechadas M1 de USD/BRL pelo Yahoo BRL=X, com Biquote USDBRL como alternativa quando faltam cobertura ou dados recentes. A série exibe fonte, sessão, hora da última vela e estado em relação ao horário da B3. Fora do pregão a última sessão esperada continua visível. O modo WDO estimado aplica o basis atual às velas de spot e fica disponível durante o pregão com estimativa validada. Os extremos WDO max/min D-1 continuam usando OHLC diário do contrato mini.

No viés, o peso total esperado da sessão é o denominador do score. O painel mostra a fração desse peso com cotações de até 15 minutos. As séries com mais de 30 minutos ficam fora da pontuação. A confluência relativa de EUR e emergentes aparece em seu card, sem reaplicar 40% à pontuação geral. O viés indicativo de compra ou venda pede score de magnitude 25, concordância e cobertura de pelo menos 60%, três grupos recentes e movimento de USD/BRL de pelo menos 0,05% na mesma direção em 30 minutos. Alertas de agenda e de intervenção do BCB suspendem a classificação.

Em replay com Yahoo M5, a regra produziu 23 observações espaçadas pelo menos 30 minutos entre 27/11 e 11/12/2026, com 13 acertos sobre a direção do USD/BRL nos 30 minutos seguintes. A referência de momentum apenas do USD/BRL obteve 56,2% em 162 observações do mesmo período. A amostra mede direção no câmbio à vista, sem custos de execução, e é insuficiente para validar vantagem no WDO.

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


### Sobrescritas manuais

A area administrativa permite sobrescrever DOLAnterior, DXY0855, TaxaDI, USDComercial e DiasDI para o pregao ativo. Cada valor aparece com origem MANUAL; valores fora dos limites sao rejeitados pelo backend. Campos vazios voltam a usar a fonte automatica. DXY manual nao e rotulado como fechamento oficial de 08:55 (`dxyFinal=false`) e os niveis permanecem provisorios. As sobrescritas sao guardadas em `/data/config.json` e expiram logicamente na virada do pregao, sem apagar a configuracao historica.


### Publicacao de parametros manuais - VPS 11/12/2026

Commit `9070d84` publicado por fast-forward. Configuracoes protegidas agora permitem DOLAnterior, DXY0855, TaxaDI, USDComercial e DiasDI; sobrescritas persistem em `/data/config.json`, valem somente para o pregao atual, sao marcadas MANUAL e podem ser limpas para retornar ao automatico. DOL exige tick de 0.5; DiasDI exige inteiro; backend rejeita valores invalidos e usa escrita atomica. A VPS foi publicada sem copiar dados locais ou criar sobrescritas manuais na producao. No estado da verificacao, `DOLAnterior=null` e `levels=null` por ausencia de fechamento DOL cheio validado; esse bloqueio e intencional.


## Gate de alerta macro extremo - 11/12/2026

O alerta macro extremo reutiliza exclusivamente os sinais ja calculados pelo motor cambial. USD/MXN, EUR/MXN e EUR/BRL devem estar ativos, nao stale e com idade <=15 minutos; pelo menos dois precisam apontar para a mesma direcao, e EUR/BRL e obrigatorio. DXY ou EUR/USD precisa fornecer ao menos um sinal global fresco. Score total >=70, score relativo do par >=65, concordancia >=75% e freshPct >=90%. BCB inativo e janela 08:55-17:30 BRT.

A interface so dispara se o coletor nao reportar erro e `updatedAt` tiver entre -5 e 45 segundos de idade; o gate de preco brasileiro tambem exige `price.confiavel=true`, Mesa nao stale, spotAgeSeconds entre 0 e 60 e `estimadoWdo` finito. Sao necessarias duas atualizacoes distintas do coletor. A UI pisca e toca o som uma vez por episodio; nao envia WhatsApp. USD/RUB nao integra o gatilho enquanto nao houver fonte ativa validada. Os thresholds sao filtros heur?sticos conservadores, nao probabilidade calibrada; validar em historico antes de publicar VPS.


## Macro alert historical validation and shadow collector - 2026-12-11

Historical M5 data came from Yahoo Finance Chart API (22 symbols, last 59 days), an unofficial public feed. The USD/BRL target used Yahoo BRL=X, an indicative spot proxy; it is not the B3 DOL/WDO contract. The backtest cannot reconstruct BCB intervention, exact data publication timestamps, Mesa/B3 price-quality gate or execution costs. Only one extreme episode appeared, which is insufficient to validate thresholds. Therefore CHARRAL_MACRO_ALERT_ENABLED defaults to 0 and operational alerts remain disabled.

The macro_signal_log collector stores the full M5 signal vector every 5 minutes on weekdays 08:00-18:30 BRT, including overall and relative scores, concordance, freshness, BCB flag, collector errors and price reliability/spot/Mesa timestamps. This is shadow research data, not a market feed redistribution or B3 confirmation.

## WDO diário gratuito — 2026-12-11

O gráfico agora prioriza OHLC diário do contrato Mini Dólar via endpoint histórico público da brapi (`/api/v2/futures/historical`), sem chave se a rota continuar disponível. A documentação classifica futuros como dados de fim de dia; a chamada real neste ambiente retornou 31 candles WDO até 10/12/2026, sem incluir ainda o pregão esperado de 11/12. O painel mostra o histórico, marca a série como atrasada e não finge que o último candle é de hoje. A coleta tenta às 20h BRT em dias úteis e faz poucas novas tentativas até 21h30 para respeitar a franquia mensal.

O viés no fechamento usa apenas WDO: preço de fechamento, MM5, MM20, retorno de cinco pregões e direção do último candle. Só apresenta compra/venda quando todos apontam juntos; caso contrário mostra neutro. Se a série não incluir o pregão esperado ou tiver menos de 20 pregões, mostra aguardar. É uma leitura diária para o próximo pregão, não um gatilho intradiário nem recomendação de execução. O plano grátis não fornece M1/M5 de WDO.

Binance `USDBRLUSDT` é perpétuo cambial de USD/BRL com margem em USDT, e não contrato futuro WDO da B3. É exibido apenas em comparação separada; nunca alimenta o viés WDO. A fonte operacional encontrada para o VPS é a tabela pública de histórico do Investing.com: WDO e DOL entregam abertura, máxima, mínima, fechamento e volume diário, incluindo o pregão de 11/12/2026. Como o Investing bloqueia chamadas diretas do VPS, o coletor usa o proxy de leitura `r.jina.ai`, valida a tabela e mantém cache de 15 minutos; não usa frame nem coleta DOM do navegador. Se o proxy responder desafio ou deixar de fornecer uma linha completa, o sistema mantém a última série válida e marca o gráfico como atrasado.
