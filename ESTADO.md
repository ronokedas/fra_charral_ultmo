# ESTADO — Homologação CHARRAL Central de Operações v2

**Status atual: GATE OPERACIONAL BLOQUEADO** - DOL cheio 10/12 agora disponivel via B3 DOLF27 (ultimo preco 5793.5; sessao inferida e cross-check DOL/WDO); DXY +0.22% e referencia do ultimo pregao; DXY 08:55 de hoje e spot atual ainda pendentes. Niveis calculados como PROVISORIOS; nao liberar operacao.

## Correção desta etapa — DOLAnterior

**Causa reproduzida:** a consulta Mesa do Dólar retornava DOLF27 com último negócio em 09/12/2026 18:29 BRT, portanto não correspondia ao pregão de referência 10/12. O código então usava como fallback o fechamento do WDOF27 (mini) e gravava esse número como DOLAnterior. A resposta brapi identificou explicitamente o ativo como minicontrato WDO e trouxe close=5802.

**Correção aplicada em `app.py`:**
1. Removido o fallback WDO mini como substituto do DOL cheio.
2. `buscar_dolar_futuro` agora só aceita o DOL cheio do vencimento esperado, na data de referência e após 17h BRT; se a fonte não comprovar isso, retorna `None`.
3. Adicionado retry automático a cada 5 minutos quando `DOLAnterior` estiver ausente. Quando o dado chega, só DOLAnterior e sua fonte são atualizados; TaxaDI, USDComercial e DiasDI permanecem congelados.

## Evidências de execução

- Backup pré-edição: `app.py.bak-dol-strict-20261211`, SHA-256 `9B821F4084FD978AB869DA77316E3285044E580137F56CAD10F6953091B09F23`.
- `docker compose up -d --build`: exit 0; container `sischarral-app` running healthy.
- `python -m py_compile app.py`: exit 0.
- Teste da fonte stale: Mesa com DOLF27 de 09/12 foi rejeitada; apenas uma chamada HTTP foi feita, sem consultar brapi WDO — PASS.
- Teste positivo mockado: DOLF27 em 10/12 às 18:25 BRT retornou 5794 — PASS. **Esse valor foi apenas fixture de teste e não foi gravado.**
- Teste de retry: preencheu DOLAnterior e preservou os outros parâmetros congelados — PASS.
- Teste de throttle: não repete antes de 5 minutos — PASS.
- `curl.exe -i http://127.0.0.1:8091/health`: HTTP 200 e JSON `{"ok": true, ...}`.
- API real: operação 11/12/2026, referência 10/12/2026, DOLAnterior continua null e levels ausentes — comportamento seguro enquanto o fechamento não é verificado.
- Selenium: 15 cards, sem overflow em 1920x1080 e 1366x768; detectou GET `/favicon.ico` HTTP 404 (fora do escopo desta correção, registrar para fase UI).

## Situação da fonte real

- Mesa API respondeu HTTP 200, mas `updated=2026-12-09T22:05:10Z`; DOLF27 `ultimo=5703.5`, último negócio em 09/12 18:29 BRT. Não é o fechamento de 10/12.
- brapi WDOF27 retornou close 5802, mas é o minicontrato WDO e foi corretamente rejeitado como DOL cheio.
- Fontes web secundárias são inconsistentes para 10/12: Investing exibiu 5771,50 em um resultado de busca e 5794,00 na página aberta; Notícias Agrícolas exibiu 5797,50 às 18:07 (não é o fechamento final); ADVFN exibiu 5700,00. Nenhuma foi usada para gravar valor.
- B3 define DOL como contrato cheio cotado em BRL por USD 1.000; preço de ajuste não substitui o último negócio/fechamento pretendido.

## Pendências

1. Aguardar a rotina de retry de 5 minutos; se Mesa continuar stale, manter DOLAnterior=null até surgir outra API pública/gratuita licenciada. Profit Pro, WDO, ajuste, cotação parcial, scraping B3 e fonte paga são proibidos como substitutos.
2. Validar DXY0855 de 11/12 somente após 08:55 BRT.
3. Corrigir favicon 404 em fase separada.
4. Login administrativo/persistência, áudio TTS físico e WhatsApp continuam pendentes; WhatsApp exige autorização explícita.
5. Spot ao vivo: Biquote tick 404 e Yahoo live stale; candle histórico exato 16:55 de 10/12 foi validado por Biquote+Yahoo na mesma vela (diferença 1,05 pontos).

## Integridade
- Container saudável; volume persistente preservado.
- Sem commit; sem alteração na VPS.
- Status: BLOQUEADO — correção de integridade aplicada; feed público do DOL cheio ainda stale.
- Próximo passo: reconsulta automática da Mesa DOLF27; quando o DOL fechar com timestamp correto, validar DXY0855 e executar o deploy-vps com backup verificado.

## Continuação — auditoria de fontes públicas/gratuitas (11/12/2026)

**Decisão do usuário:** CHARRAL não pode depender do Profit Pro nem do PC local. Todas as fontes devem ser públicas e gratuitas. O VPS será a execução final quando o gate de dados estiver aprovado.

**Alterações aplicadas:**
1. Agenda migrada para Biquote Calendar API documentada, endpoint /api/calendar. Teste real: verified=true, 7 eventos USD/BRL relevantes.
2. USDComercial: candle M5 Biquote 16:55–17:00 BRT agora exige validação Yahoo BRL=X na mesma vela, tolerância máxima de 5 pontos. Em 10/12: Biquote 5.78075, Yahoo 5.77970, diferença 1.05 pontos — PASS.
3. PTAX deixou de preencher USDComercial; permanece como referência separada.
4. Histórico WDOZ26 fornece somente máximas/mínimas do mini; nunca DOLAnterior.
5. Migração de base congelada invalida valores antigos de DOL/spot que não tenham fonte e validação exigidas.
6. Mesa DOL recebe stale=true se o último negócio for de outro pregão ou tiver mais de 25 minutos. A UI oculta o preço stale, mostra B3 DESATUALIZADA, price.confiavel=false e suspende alertas.

**Bloqueio externo:** Mesa API continua com DOLF27 de 09/12 18:29 BRT e updated 09/12 19:05 BRT. OpenAPI da Mesa tem somente /futuro, sem endpoint histórico. brapi informa que, sem token, aceita apenas WIN/WDO; histórico DOL exige plano Pro. A página histórica/boletim B3 veda coleta automatizada. Não foi encontrada fonte pública/gratuita licenciada alternativa para o fechamento DOL cheio. Não usar Profit Pro, WDO, preço de ajuste, PTAX, scraping B3 ou fonte paga como substituto.

**QA final desta etapa:**
- Docker build/up: exit 0; container sischarral-app healthy em 127.0.0.1:8091.
- python -m py_compile app.py: exit 0.
- node --check static/charral-central-operacoes.js: exit 0.
- Teste real de coleta: DOLAnterior=null; USDComercial=5780.75 com cross-check; TaxaDI=13.6499893153; extremos WDO=5805.0/5719.5; níveis que dependem de DOL bloqueados.
- fetch_mesa_futuro: stale=true, idade 107366s; API price.confiavel=false — PASS.
- Playwright headless: HTTP 200; 1920x1080 e 1366x1080 sem overflow; pill B3 DESATUALIZADA; referência DOL oculta; PLAYWRIGHT_QA_PASS.
- /health: HTTP 200; container healthy. Volume persistente preservado.
- Backup adicional: app.py.bak-public-sources-20261211. Sem commit/push/deploy e sem alteração no VPS.

**Status:** BLOQUEADO até a fonte pública gratuita disponibilizar o DOL cheio com fechamento do pregão correto ou surgir outra API pública/gratuita licenciada. Retry do DOL permanece automático a cada 5 minutos. Após DOL fresco e DXY0855 validado, seguir deploy-vps: backup verificado, commit/push por fase, pull --ff-only, rebuild e QA. Nunca copiar banco local para produção.

Ajuste adicional de consistência histórica: a rotina de replay deixou de usar fechamento diário Yahoo como USDComercial e agora exige candle M5 16:55–17:00 BRT com cross-check Biquote/Yahoo; DXY histórico exige candle exato 08:50–08:55, sem último preço aproximado. Sem vela exata, o campo fica indisponível.

## Auditoria visual CHARRAL — 11/12/2026 (somente diagnóstico; sem alteração de UI)

- Arquétipo: A — Alta Densidade / Missão Crítica (terminal de trading). Identidade atual preservada: dark graphite/navy, teal/cyan analítico, verde/vermelho semântico, tipografia Space Grotesk + números compactos.
- Capturas Playwright reais: artifacts/homologacao/design-viewport-1920.png, design-viewport-1366.png, design-audit-390x844.png; métricas em design-metrics.js/design-audit.js.
- Preflight: Docker healthy, /health HTTP 200; logs mostram Mesa DOL stale e Biquote live USDBRL 404; git status já tinha alterações anteriores. Nenhum arquivo de UI alterado nesta auditoria.
- Evidência de layout: document scrollHeight 3451px em 1920x1080; 3916px em 1366x768; 7500px em 390x844. Layout global rola muito além da dobra; para arquétipo A, operação principal deve priorizar uma tela operacional no desktop, com detalhes secundários em tabs/drawers/áreas internas. Mobile mantém scroll, mas precisa progressão por seções e resumo fixo.
- Defeito visual confirmado: card NÍVEIS — CHARRAL FRAJOLA mistura/encavala texto de rótulo e estado (ex.: “MAXDOLaguardando”) em 1920 e 1366. Reorganizar linhas em colunas fixas (nome, valor, estado/alerta), tabular nums e widths estáveis.
- Semântica de estado: topo mostra “DADOS CONECTADOS” enquanto o card de preço mostra “B3 DESATUALIZADA”; gráfico exibe selo “AO VIVO” embora timestamp da última vela seja 10/12 20:44 e não atual. Fazer status por fonte/por painel e distinguir LIVE / ATRASADO / SEM DADO / HISTÓRICO; remover AO VIVO se candle não for fresco. Isso é prioridade de confiança operacional.
- Hierarquia: o gauge de confluência ocupa área grande; WDO estimado está sem preço válido. Quando DOL/WDO estiver indisponível, reduzir a área do gauge e promover estado de indisponibilidade + timestamp/fonte para o centro de atenção, sem fabricar valor.
- Densidade e legibilidade: rótulos e ticker de 9.5–11.5px; contraste medido dos exemplos >7:1, portanto contraste base bom. Em mobile e cards densos, labels menores que 12px ficam difíceis; alvo recomendado 12–13px em dados/labels e 20–28px para preço principal quando válido.
- Ticker superior: animação/duplicação ocupa faixa contínua e os itens entram parcialmente cortados (x negativo durante a animação); manter continuidade, mas garantir pausa no hover/foco, leitura acessível e seleção de instrumentos prioritários. Em mobile, não deixar o ticker consumir a primeira área útil.
- Layout: bordas arredondadas, gradientes e brilhos dão aparência SaaS premium, mas o terminal pode ficar mais institucional com painéis mais planos, bordas hairline, raio 6–8px e menos glow. Preservar paleta; sem redesenho total.
- Mobile: navegação inferior está presente com 7 atalhos de 56x63px, mas tela mede 7500px; priorizar operação, gráfico e níveis, recolher panorama macro/agenda/configurações em navegação secundária. Sem overflow horizontal do documento nas três viewports.
- Referências de pesquisa (padrões, não copiar marca/layout): Density Trading Terminal — scan rápido com dados tabulares, painel e chart (https://www.densityui.com/examples/stock-trading-tool/); Hedge UI (26/11/2026) — densidade sem ruído, tipografia 12–13px, números alinhados e cor semântica (https://www.hedgeui.com/blog/trading-platform-ui-design-density-typography-colour); Bloomberg Terminal como referência de painel multi-ativo e hierarquia de dados (https://data.bloomberglp.com/professional/sites/10/539617_BPS_OVW_FAQ_LFSH_DIG.pdf).
- Ordem recomendada de execução futura: P0 status LIVE/stale/sem dado e timestamp do gráfico; P1 corrigir sobreposição do card Níveis; P1 reequilibrar primeira dobra desktop e reduzir scroll global; P2 tipografia/ticker/mobile; P3 superfícies e acabamento.
- Estado da tarefa: diagnóstico concluído, implementação NÃO iniciada nem aprovada nesta etapa. Aguardar aprovação do usuário do escopo visual antes de alterar UI.


## Modernização visual — backup e prévia (11/12/2026)

- Plano de modernização aprovado; backup completo do projeto e volume persistente realizado antes de qualquer edição de produção.
- Projeto: `C:\Users\ronok\Backups\CHARRAL\CHARRAL_pre-design_20261211_005814.zip` — SHA-256 `8435FA8C89235D977DC2ECCCBF35C7E31C8367EF50A2C330EA0573AFE14EAF77`; ZIP validado, 462 entradas, inclui `.env`.
- Dados: `C:\Users\ronok\Backups\CHARRAL\CHARRAL_data-volume_20261211_005814.zip` — SHA-256 `AC6FA132B495646084BACA40AC162CC774ACE039D57226A8B96BE5968E0BE462`; ZIP validado, contém 5 arquivos do volume real `sischarral_sischarral-data` (`/data`).
- Prévia isolada: `artifacts/design-preview/index.html`; screenshots 1920x1080, 1366x768 e 390x844. Mantém identidade CHARRAL e aplica status por fonte, painel de níveis em colunas fixas, gráfico sem selo LIVE enganoso, densidade de terminal, surfaces mais planas e navegação mobile resumida.
- QA Playwright `node artifacts/design-preview/preview-qa.js`: exit 0; 1920x1080 scrollWidth/Height 1920/1080; 1366x768 1366/768; 390x844 390/1460; zero overflow horizontal.
- A prévia usa apenas estados demonstrativos explícitos, sem fabricar preços.
- Nenhum arquivo de produção foi modificado; serviço/container/volume permanecem intocados. Aguardar aprovação da prévia visual para implementar.


## Modernização visual aplicada — 11/12/2026

- Usuário aprovou a primeira referência. Aplicada ao sistema local em `static/index.html` e `static/charral-central-operacoes.js`; mantidos recursos e IDs funcionais. Sem alterar fórmulas, backend de mercado, banco ou volume.
- Faixa operacional por fonte (DOL cheio, spot, DXY 08:55, coleta API), status LIVE/HISTÓRICO/SEM SÉRIE do gráfico calculado por frescor e confiança, remoção de selo AO VIVO enganoso, status API separado de qualidade de mercado, níveis em colunas alinhadas, origem do extremo D-1 identificando WDO mini, layout bento com gráfico e níveis em primeiro plano, mobile reorganizado.
- Componentes mantidos: bias, preço estimado, agenda, chart com timeframes e pan/zoom/crosshair, níveis/alertas/voz, extremos, VTC/PTAX, par, confluências, panorama, juros, parâmetros, resumo TTS/cópia, configurações, drawer, som e Wake Lock.
- Tokens mais planos e radius 8px; `--faint:#8093A0`. Contraste medido: labels 6,90:1; status 5,84:1; valor 15,62:1; notas 5,51:1.
- Rebuild necessário porque Dockerfile copia `static` para a imagem e não há bind mount de código; `docker compose up -d --build` concluiu e volume `/data` foi preservado.
- QA: `python -m py_compile app.py`, `node --check static/charral-central-operacoes.js`, `git diff --check` todos PASS. Playwright em 1920x1080, 1366x768, 768x1024 e 390x844 sem overflow horizontal. Chart/níveis na primeira dobra desktop; chart/níveis imediatamente após faixa no mobile.
- Ações reais Playwright: timeframe 1m→5m, abrir/fechar drawer, accordion e toggle de alerta de nível; todos PASS. Reload + 11,2s = 3 requests `/api/state`; zero console errors e zero HTTP >=400.
- `/health` HTTP 200 `{"ok":true}`; API state `updatedAt` presente, 6000 candles históricos e agenda verified=true. Dados indisponíveis continuam sem substitutos: DOLAnterior null, spot null, WDO estimado null, confiança false, Mesa stale.
- Capturas finais em `artifacts/homologacao/visual-final-*.png`; QA scripts `visual-final-qa.js` e `visual-final-deep-qa.js`.
- Não houve commit/push/deploy VPS. Gate de dados permanece pendente: sem DOL cheio público/gratuito fresco e spot live confirmado.


## Retomada da Central de Operacoes v2 - 11/12/2026 01:58 BRT

Este registro SUPERA a secao anterior "Modernizacao visual aplicada". O usuario esclareceu que o arquivo `Downloads\Qwen_html_20261210_whtmi9ano.html` e a referencia visual absoluta: nao usar a previa anterior como direcao de layout.

- Referencia SHA-256: 4AB6584A4070DFA8F7CD139CF8F3C4765F735E6FF3997039E3FECD125567264E; arquivo original permaneceu intacto.
- Projeto local: `C:\Users\ronok\sischarral`; servico `sischarral-app` healthy em `127.0.0.1:8091`; volume `/data` preservado; sem commit, push ou deploy VPS.
- Restaurada a composicao visual da referencia: 15 cards na mesma ordem; 146 IDs funcionais preservados; 7 controles demo removidos. Removida a faixa `sourceStrip` e overrides visuais da previa. Tokens, cores, fontes, breakpoints e contagem de colunas preservados; correcoes tecnicas limitadas a minmax, min-width, quebra de fonte, clip do glow e alvos minimos.
- Playwright PASS em 1920x1080, 1366x768, 768x1024, 390x844 e 360x800; scrollWidth igual ao viewport em todos. Zero erros de console e zero HTTP >=400. Timeframe, pan/zoom/double-click, drawer, accordion, toggle de alerta, ticker hover pause e navegacao testados. Polling: 3 requests `/api/state` em 11.2s.
- Login real pela UI e persistencia idempotente de configuracao testados. URL/destino WhatsApp mascarados; senha limpa do campo e nao impressa. Clipboard de parametro/resumo PASS. TTS UI alterna Ouvir resumo/Parar e usa pt-BR; audio fisico nao foi ouvido. Mensagem WhatsApp nao enviada por ser acao externa.
- Dados atuais: DOLAnterior=null (DOLF27 Mesa stale; WDO mini 5802 rejeitado); DXY0855=null ate candle exato 08:50-08:55 BRT; TaxaDI=13.649989315282562; USDComercial=5780.75 (candle M5 anterior 16:55-17:00 com cross-check); DiasDI=12. Spot, basis e estimadoWdo null; price.confiavel=false; VTC aguardando PTAX 10:15.
- VTC local nao importa FRP0 da API publica. Usa PTAX oficial BCB + preco local confiavel ou FRP0 manual. Historico, resultado de toques e VTC nao recebem preco se confiabilidade falhar.
- A paleta exata exige `--faint:#5E7482`, contraste medido 3.59:1 sobre surface; mantido por ordem explicita de fidelidade visual. Switch visual 38x21; wrapper clicavel >=24px.
- Evidencias em `artifacts/homologacao/reference-v2-*.png` e scripts `reference-v2-qa.js`, `reference-v2-config-ui-qa.js`, `reference-v2-copy-tts-qa.js`, `reference-v2-accessibility-qa.js`, `vtc-local-only-qa.py`.
- Proximo passo: manter retry automatico DOL; aguardar DOL cheio publico/gratuito fresco e candle DXY exato. Nao importar valores WDO, DOL stale ou FRP0 publico nao validado. Deploy VPS continua bloqueado e requer etapa/autorizacao separada.


### QA adicional - audio e Wake Lock (11/12/2026 02:00 BRT)
- AudioContext foi criado e resumido no primeiro pointerdown; master sound iniciou ON e alternou OFF/ON: PASS com stub controlado do browser.
- Wake Lock screen request, release manual e rearm apos visibilitychange: PASS com stub controlado do browser.
- Nao houve teste de audio fisico nem de bloqueio de tela em hardware real; nenhuma mensagem WhatsApp foi enviada.


## Continuidade — auditoria de fontes (11/12/2026)

A investigação confirmou que o BDI oficial da B3 traz preço de fechamento separado do ajuste. No boletim de 09/12, DOLF27 fechou em 5.700,0; a última oferta de venda era 5.703,5, exatamente o valor retornado pelo campo `preco` da Mesa. Portanto, Mesa não serve para `DOLAnterior`. A coleta automatizada das páginas B3 Hub de Dados Públicos/Pesquisa por Pregão é expressamente vedada; BDI fica restrito a conferência manual. UP2DATA exige contratação.

Para spot ao vivo, `exchangerate.dev` é uma candidata indicativa gratuita com atraso declarado de 15 minutos e metadados de frescor. Ainda não foi validada em pregão contra a mesma vela Biquote/Yahoo e não substitui a vela exata 16:55–17:00. Biquote tick segue HTTP 404; o OHLC M5 observado estava mais de 5h atrasado; Yahoo BRL=X retornou HTTP 429; Mesa spot fechado divergiu cerca de 11 pontos da vela validada. Nenhum código ou banco foi alterado. `DOLAnterior` permanece indisponível e deploy VPS bloqueado.

Próximo passo: validar exchangerate.dev durante o pregão em janela alinhada com Biquote/Yahoo e continuar busca por fonte DOL cheia pública, gratuita e com automação autorizada.


## Publicacao de revisao no VPS - 11/12/2026 02:47 BRT

- Publicacao autorizada explicitamente pelo usuario com o gate de dados pendente, exclusivamente para revisao visual/tecnica. Isso nao libera operacao de mercado.
- Commit publicado: `85935f7` (`Deploy CHARRAL operations terminal with data safeguards`). `git push origin main` exit 0; VPS `git pull --ff-only` exit 0 (fast-forward).
- Backup pre-deploy no VPS: `/home/ubuntu/backups/charral/20261211T053901Z/backup.tar.gz`; 104.255 bytes; SHA-256 `1b13afe2cb25241eb847a9aa19b0d32eac37f710d96521930a32ea05b8949306`. Inclui `compose.prod.yaml`, `.env` e snapshot consistente do volume `charral-data` (SQLite via API backup + JSONs).
- Restore testado em volume descartavel: arquivos `alert_sent.json`, `params_frozen.json`, `sischarral.db`, `vtc.json`; contagens no snapshot: `score_log=1176`, `touches=64`, `price_log=8793`; `RESTORE_VERIFY=PASS`; volume descartavel removido.
- Rebuild remoto: `docker compose -f compose.prod.yaml up -d --build`; build concluido, container `charral-app` running/healthy. Volume original `charral-data` continuou montado em `/data`; nenhum banco local foi enviado.
- Contagens apos deploy: `score_log=1179` (3 registros novos durante a operacao continua do servico), `touches=64`, `price_log=8793`. Nenhuma contagem diminuiu; o volume nao foi recriado.
- Verificacao interna: `/health` HTTP 200 `{"ok": true}`; `/api/state` retornou estado parseavel e atualizado. Publico: raiz HTTP 200 (69.490 bytes), `/health` HTTP 200, `/api/state` HTTP 200, `charral-central-operacoes.js` HTTP 200 (56.610 bytes), `/api/config` HTTP 401 sem autenticacao.
- Playwright contra o dominio publico: 1920x1080, 1366x768, 768x1024, 390x844 e 360x800; 15 cards; zero overflow horizontal; timeframe, drawer, accordion, alerta por nivel e ticker testados; zero erros de console e zero respostas HTTP >=400. Script `artifacts/homologacao/vps-deploy-qa.js`; capturas `vps-deploy-*.png`.
- Dados reais apos deploy: `DOLAnterior=null`; DXY0855=0.22 mas `dxyFinal=false` (referencia anterior, nao final); USDComercial=5780.75 (candle M5 16:55-17:00 do pregao anterior validado); spot=null; estimadoWdo=null; `confiavel=false`; Mesa DOLF27 stale=true. UI mantem DOL/spot/estimativa ausentes e VTC aguardando.
- Logs sem traceback/erro novo; alertas conhecidos: Biquote live USDBRL HTTP 404, Yahoo BRL=X stale e Mesa DOL de 09/12 rejeitada. Nenhuma fonte substituta foi habilitada.
- Compose de producao `compose.prod.yaml` permanece untracked/local do servidor e foi preservado. O worktree remoto segue com esse unico arquivo nao rastreado.
- URL publica: `https://charral.4dtech.com.br/`.


## Ajustes de parametros, grafico e agenda - 11/12/2026

- Layout: card `Vies do dia - Europa x Mexico` no segundo card; estimativa WDO movida para depois de extremos/VTC. Card de parametros diarios em largura total com botao `Copiar parametros`.
- Parametros exibidos e copiados com precisao consistente: DOLAnterior 5793.5; DXY0855 +0.22% (ultimo pregao, provisoria); TaxaDI 13.65%; USDComercial 5780.75; DiasDI 12; F10 +/-24 pontos.
- DOL cheio recuperado por fallback da cotacao publica B3 DOLF27: `curPrc=5793.5`, consulta 11/12 03:14 BRT, sessao 10/12 inferida em pre-abertura. DOL/WDO do mesmo snapshot: max/min DOL 5804.5/5720.0; WDO 5805.0/5719.5; ultimo DOL/WDO 5793.5/5793.0. WDO serve somente como cross-check; nao e substituto. API nao informa timestamp individual do ultimo negocio; nao confundir com ajuste oficial.
- `atualizar_params_agendados` agora cria a base no primeiro startup/troca do pregao e tenta recuperar DOLAnterior ausente a cada 5 minutos, sem substituir por WDO. Teste de integracao com `params_frozen.json` temporario: `PARAMS_RETRY_INTEGRATION_TEST=PASS` (DOL 5793.5 e niveis calculados).
- Niveis Frajola calculados como PROVISORIOS: MaxDol 5837.7; Abertura 5806.2; Preco Justo 5788.1; MinDol 5789.7. DXY atual 11/12 ainda depende da vela 08:50-08:55; spot atual segue null e WDO estimado permanece indisponivel.
- Grafico: overlays MaxDol/MinDol/Preco Justo e WDO MAX/MIN D-1; velas estimadas Yahoo BRL=X + basis, filtradas para horario B3 09:00-18:30. Timeframe Pregao recua para a ultima sessao disponivel quando nao ha candles no dia atual. UI informa explicitamente que nao sao negocios executados do WDO.
- Agenda: Brasil + EUA, 3 eventos BRL e 2 USD no teste; card superior informa os dois pais mesmo sem evento 3 estrelas com horario exato. Eventos sem horario nao acionam alertas temporizados.
- Juros: Treasury EUA 2Y 4.78%, 5Y 4.78%, 10Y 4.93% (10/12); Brasil Selic 13.75% (11/12), CDI anualizado 13.65% e Focus. SGS filtrada para nunca aceitar data futura.
- QA local via Playwright headless, perfil separado `chrome-muse-audit`: 1920x1080, 1366x768, 768x1024, 390x844, 360x800; sem overflow horizontal; 36 corpos de candle no viewport de 5m; overlays Frajola e WDO presentes; copy com valores precisos; timeframe 1m-5m e Pregao - ultima sessao PASS; agenda BRL/EUA PASS; juros EUA/Brasil PASS; zero erros de console, page e HTTP. Resultado `artifacts/homologacao/parameter-agenda-local-qa-result.json`; capturas desktop/mobile em `artifacts/homologacao/parameter-agenda-*.png`.
- Docker local: rebuild concluido, container healthy, `/health` HTTP 200. VPS ainda nao atualizado nesta etapa; proximo passo e backup do volume de producao, deploy de codigo e QA publico. Gate operacional continua BLOQUEADO ate DXY 08:55 do dia, spot atual e validacao com PC desligado.


## Fechamento DOL, parametros e confluencia cambial - 11/12/2026 04:25 BRT

- Pesquisa historica cruzada: DOLF27 (DOL cheio, janeiro/2027) fechou 10/12 em 5.799,50. Noticias Agricolas apresenta a tabela com fonte B3; ADVFN confirma 5.799,50 e indica fechamento em 10/12 as 18:25. Valor anterior 5.793,50 descartado. O fechamento exato permanece 5799.5 internamente; a UI e o clipboard mostram `5800` (quatro algarismos, sem separador).
- `USDComercial` permanece 5780.75 internamente, exibido/copied como `5781` (quatro algarismos, sem separador). `TaxaDI` BCB SGS 4389 = 13.649989315282562, exibida/copied como `13,650` (tres casas decimais). DXY +0.22% preservado como referencia do ultimo pregao, provisoria ate a vela do dia fechar.
- A API B3 `instrumentQuotation` foi removida do coletor automatico de DOLAnterior porque `Msg.dtTm` e timestamp da consulta, nao do negocio; nao prova o fechamento. Mesa stale continua rejeitada. O valor 5799.50 foi congelado manualmente para a sessao de 11/12 com origem Noticias Agricolas/B3 e cross-check ADVFN; pregoes futuros voltam a bloquear niveis se nao houver fonte valida.
- Vies internacional: score agora incorpora diferencial de forca relativa entre DXY/EURUSD e USD/MXN, EUR/MXN, EUR/BRL. EUR/MXN e EUR/BRL entram como sinais separados no score; o fator derivado tambem ajusta o score geral. Dados stale sao excluidos da contribuicao e identificados como `sem dado fresco`; nao entram no calculo. Card renomeado para `Confluencia cambial - EUR x emergentes`, com EUR/USD, USD/MXN e cruzamentos EUR/MXN/EUR/BRL.
- Teste sintetico do exemplo do video: DXY -0.35%, EUR/USD +0.34%, USD/MXN +0.25%, EUR/MXN +0.59%, EUR/BRL +0.27% => confluencia +85 e score geral +33 (comprado fraco). Isso e teste unitario do comportamento descrito, nao backtest.
- Leitura real da coleta em 11/12 04:24 BRT: score geral +5 (neutro/misto); confluencia relativa +28 (compradora). EUR/BRL estava stale (192 min) e foi excluido; series frescas usadas explicitadas como USD/MXN e EUR/MXN. O painel informa que o score geral ainda nao confirmou a direcao da confluencia.
- Niveis calculados com base DOL 5799.50 e DXY do ultimo pregao, ainda PROVISORIOS: abertura 5812.3, preco justo 5788.1, MaxDol 5843.7, MinDol 5795.7.
- Backup antes das alteracoes: `artifacts/backups/bias-parameters-20261211_041341/` (app.py, index.html, JS e params_frozen.json).
- QA: `python -m py_compile app.py` exit 0; `node --check static/charral-central-operacoes.js` exit 0; `git diff --check` exit 0; Docker build/up exit 0 e container healthy; `/health` HTTP 200. Playwright headless em 1920x1080, 1366x768 e 390x844: parametros/formatos, card cambial e sem overflow horizontal - PASS; zero erros de console e HTTP >=400. Clipboard real: DOLAnterior 5800, USDComercial 5781, TaxaDI 13,650 - PASS. Teste sintetico da confluencia - PASS.
- Sem backtest. Sem commit, push ou deploy VPS.


## Configuracoes manuais dos parametros - 11/12/2026 04:58 BRT

- Area protegida de Configuracoes agora aceita DOLAnterior, DXY0855, TaxaDI, USDComercial e DiasDI manuais. Campos vazios removem apenas a sobrescrita daquele parametro; o botao limpar retorna tudo para fontes automaticas.
- Persistencia em `/data/config.json`, com escopo do pregao atual (`operacao` ISO). Ao virar o pregao, a sobrescrita anterior deixa de ser aplicada automaticamente.
- Backend valida tipo, finitude, limites, tick de 0,5 no DOL e inteiro em DiasDI; grava config.json por escrita atomica e retorna HTTP 500 se persistencia falhar. Fonte exibida `MANUAL - definido nas Configuracoes`. DXY manual continua `dxyFinal=false` e os niveis permanecem provisorios; a API publica de parametros nao anuncia DXY manual como vela oficial 08:55.
- Teste isolado com admin de QA: POST 200; cinco valores aplicados; niveis recalculados (abertura 5812.3, justo 5788.1, maxima 5843.7, minima 5795.7); reload preserva os cinco inputs; DOL 999 rejeitado HTTP 400; limpar restaura coleta automatica. Playwright 1920x1080, 1366x768 e 390x844 sem overflow, sem erros de console. (13 verificacoes de aceite).
- Backup local pre-edicao: `artifacts/backups/manual-settings-20261211_045050/data-volume.tgz`, 135509 bytes, SHA-256 `5a243772f738a0365aad3854766bd83988f845cd33ca66dc07d5c85e86a05586`; `PRAGMA integrity_check=ok`, contagens SQLite restauradas: score_log 1009, touches 38, price_log 10878.
- Container local reconstruido e healthy. Configuracao manual da base real local continua desativada (`MANUAL_CONFIG_ACTIVE=False`); valores de QA ficaram apenas em container isolado.
- Backup VPS criado e restaurado em descartavel: `/home/ubuntu/backups/charral/20261211T080446Z/backup.tar.gz`, 122875 bytes, SHA-256 `bf409ed992d1794036119f16de8b8f935f6e662f0f69baf45186695d6016b091`; restore `integrity_check=ok`, score_log=1205, touches=64, price_log=8793.
- Preflight VPS: `charral-app` healthy; publico `/health` HTTP 200; container usa volume persistente `charral-data`; compose.prod.yaml nao rastreado preservado. O container nao publica 8091 no loopback do host; o acesso e via Caddy/HTTPS. Logs somente com warnings conhecidos de spot stale/Biquote.
- Publicacao concluida: commit `9070d84` (`Integrate relative FX bias and manual daily parameters`) enviado ao origin e VPS atualizado por `git pull --ff-only`; rebuild `docker compose -f compose.prod.yaml up -d --build` exit 0.
- VPS: `charral-app` healthy; `https://charral.4dtech.com.br/health` HTTP 200; `/api/state` HTTP 200; `/api/config` sem autenticacao HTTP 401. Playwright headless publico em 1920x1080, 1366x768 e 390x844: card cambial, cinco parametros, campos manuais protegidos presentes, sem overflow e sem erros de console.
- Dados VPS preservados: backup antes do deploy; PRAGMA integrity_check=ok depois. Contagens antes: score_log 1205, touches 64, price_log 8793; depois: score_log 1207 (dois registros novos do score ao vivo), touches 64, price_log 8793. Volume `charral-data` persistente. Compose `compose.prod.yaml` untracked preexistente foi preservado.
- Producao nao recebeu parametros manuais nem dados de teste. Estado VPS: DOLAnterior null e levels null, porque Mesa segue stale e B3 instantanea nao prova o ultimo negocio. Bloqueio correto; usuario pode informar DOL e demais parametros em Configuracoes protegidas para calcular niveis provisorios.


## Grafico TradingView Lightweight Charts - 11/12/2026

- Escolha aprovada pelo usuario: TradingView Lightweight Charts. Implementacao local no CHARRAL usando o bundle standalone oficial v5.4.0, hospedado no proprio sistema (sem CDN em runtime).
- Backup antes da edicao: `artifacts/backups/lightweight-charts-20261211_061636/` com `static/index.html`, `static/charral-central-operacoes.js`, bundle anterior v4.2.3 e bundle novo v5.4.0/NOTICE. Hashes dos tres arquivos originais registrados no log de execucao.
- Substituido canvas customizado pelo chart nativo Lightweight Charts; candles continuam derivados do mesmo `priceHistory` do backend (Yahoo BRL=X + basis, rotulados como WDO estimado; nao sao negocios executados do WDO). Nenhuma fonte de mercado ou formula foi alterada.
- Timeframes mantidos: 1m, 5m, 15m, 1h, 3h e Pregao. Mantidos OHLC no crosshair e overlays de niveis MaxDol, Abertura, Preco Justo, MinDol, extremos D-1, extremos/VTC e linha WDO estimado, quando os dados existem.
- Interacoes nativas: arrastar area do grafico para pan horizontal; scroll/roda e botoes +/- para zoom horizontal; arrastar eixo direito para escala vertical; duplo clique no eixo para reset; pinch em touch; botao Ajustar para fit content e auto-scale. Atualizacoes de dados preservam a janela visivel, inclusive quando o usuario esta no historico.
- Local bundle v5.4.0 identificado no browser. `attributionLogo:true`, link de credito TradingView na nota da fonte e `/TRADINGVIEW-NOTICE.txt` servido com HTTP 200.
- QA Playwright: `artifacts/homologacao/lightweight-charts-qa.js` e `lightweight-charts-interactions-qa.js`; 1920x1080, 1366x768, 768x1024 e 390x844 sem overflow horizontal; 0 console/page errors e 0 respostas HTTP >=400. Versao reportada pelo runtime: 5.4.0; 7 canvases criados no chart.
- Interacoes verificadas por range real da API: zoom 490 -> 392 barras; pan horizontal alterou logical range; arraste do eixo direito alterou price range 5737.5-5803.1 para 5734.30-5814.60; wheel alterou logical range. Timeframe 1m -> 5m -> 1m PASS.
- Sintaxe: `python -m py_compile app.py`, `node --check static/charral-central-operacoes.js`, `node --check static/lightweight-charts.js`, `git diff --check` PASS. Docker local rebuild healthy; `/health` HTTP 200 `{"ok":true}`; JS e bundle HTTP 200.
- Capturas Playwright: `artifacts/homologacao/lightweight-charts-1920.png`, `lightweight-charts-1366.png`, `lightweight-charts-768.png`, `lightweight-charts-390.png`.
- Escopo: local concluido e homologado. Nao houve commit, push ou deploy VPS nesta etapa; VPS continua na versao anterior ate autorizacao de publicacao.


## Integracao brapi.dev Pro e gate DOL/DiasDI — 11/12/2026 08:56 BRT

- Pesquisa documental concluida: brapi futures/list, futures/quote e futures/historical exigem plano Pro; `close` e ultimo negocio, `settlement` e ajuste. BCB SGS12 e CDI diario; SGS4389 e CDI anualizado. PTAX da brapi nao substitui spot comercial 17h. B3 2026: 24/12 e 31/12 sem sessao; 09/07 com pregao normal.
- Implementado `brapi_client.py`: BRAPI_API_KEY apenas em variavel de ambiente; timeout 15s; cache JSON atomico em /data; 401/403 sem cache; 429/5xx cache sujeito a validacao de data; contratos DOL selecionados por trades/volume; historico close na data exata; settlement apenas como metadado. DiasDI conta pregoes B3 apos data operacional ate expirationDate inclusive.
- Sem chave/entitlement ou expiração validada: DOLAnterior/DiasDI permanecem null e niveis bloqueados. DXY, TaxaDI, USDComercial e seus gates existentes foram preservados; PTAX nao substitui spot. A interface agora explica se o bloqueio e DOL ou vencimento/DiasDI.
- Calendario B3 corrigido e responsivo dos cards de niveis em 1366 e 390px (sem overflow).
- Testes: `python -m py_compile` PASS; Docker build PASS; 7 testes unittest PASS (seleção de contrato, close vs settlement, data exata, HTTP403, ausência de chave, prazo B3 e datas sem sessão). Playwright local e VPS em 1920x1080, 1366x768 e 390x844: sem overflow, timeframe, drawer e accordion PASS, zero erros de console e HTTP.
- Commit `86dd913` (`Integrate BRAPI Pro DOL data gate`) publicado em origin/main e VPS via `git pull --ff-only`; Docker remoto rebuild PASS; container `charral-app` healthy.
- Backup VPS pre-deploy: `/home/ubuntu/backups/charral/20261211T115247Z/`; project.tar.gz SHA256 `fca5713bf21829a4191ac0f6d0e2e1f01bcb34ff80327815a00ec785f06b595b`; SQLite backup SHA256 `882745f3dab49ae5e4e378ea2cc26155fd208d005e39a78a4fe61d2e8138ea38`; params_frozen SHA256 `73a503ae2f4b057f859a7de2fe862dd59c6a31beca425344b5063efcb3f4527f`; vtc SHA256 `973e1b4e53d9dd246c775d04a5bc587a3207ddd1f93c02c628e9727fa0d6098b`; alert_sent SHA256 `45b88dddaeb714405aa5138a6ebf4e59cb3203def85a453fa6593bf48c00c785`. Restore test do arquivo do projeto e SQLite: PASS, `PRAGMA integrity_check=ok`; contagens antes `score_log=1251`, `touches=64`, `price_log=8793`.
- Apos deploy: `charral-app` healthy; volume persistente `charral-data -> /data`; SQLite `integrity_check=ok`; contagens `score_log=1253`, `touches=64`, `price_log=8793` (2 scores novos, nenhuma contagem caiu). Remote HEAD `86dd913`; unico untracked remoto preexistente/operacional `compose.prod.yaml` preservado.
- `compose.prod.yaml` recebeu injecao `BRAPI_API_KEY: ${BRAPI_API_KEY:-}`; variavel existe no container, mas valor esta vazio (`BRAPI_API_KEY_SET=False`, length 0). Nenhum token foi enviado ou salvo.
- Publico: `https://charral.4dtech.com.br/health` HTTP 200 `{"ok":true}`; raiz HTTP 200 (75179 bytes); `/api/state` HTTP 200 parseavel; JS principal HTTP 200 (66730 bytes); `/api/config` sem autenticacao HTTP 401.
- Playwright publico: `artifacts/homologacao/brapi-vps-1920x1080.png`, `brapi-vps-1366x768.png`, `brapi-vps-390x844.png`; zero overflow; zero console errors; zero HTTP errors; chart 7 canvases; interacoes de timeframe, drawer e accordion PASS.
- Estado real do VPS: DOLAnterior=null; DiasDI=null; levelsAvailable=false; manualParams.active=false. Logs mostram brapi key ausente, Mesa DOLF27 stale de 09/12 rejeitada, Biquote USDBRL 404/Yahoo BRL=X stale rejeitados. Sem traceback novo. Bloqueio e correto ate chave Pro e dados de DOL cheios verificaveis.
- Proximo passo unico: usuario rotaciona a chave no painel brapi e disponibiliza a nova chave por entrada segura para configurar no `.env` do VPS; depois reiniciar somente `charral-app`, confirmar entitlement Pro e dados reais. Nao enviar token pelo chat.
