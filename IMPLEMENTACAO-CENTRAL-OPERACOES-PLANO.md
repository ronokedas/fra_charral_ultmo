# CHARRAL — Plano de implementação da Central de Operações v2

**Projeto:** `C:\Users\ronok\sischarral`  
**Referência visual/funcional:** `C:\Users\ronok\Downloads\Qwen_html_20261210_whtmi9ano.html`  
**Ambiente:** local, `http://127.0.0.1:8091/`  
**Produção/VPS:** fora do escopo; nenhuma publicação remota foi feita.

## Regras invioláveis
1. Não usar exemplos, snapshots ou valores de demonstração como fonte de dados.
2. Não sobrescrever backups nem modificar o HTML original de referência.
3. Preservar parâmetros reais, fontes, regras de coleta e validação.
4. Bloquear valores divergentes/obsoletos; nunca apresentar fallback histórico como cotação atual.
5. Não alterar configuração persistida sem necessidade técnica comprovada.
6. Manter a identidade visual v2, hierarquia, tipografia, grid e interações da referência.
7. Fazer alterações mínimas e somente no ambiente local.
8. Não expor credenciais, tokens, endpoint ou destino privado do WhatsApp.

## Etapas e critérios de aceite

### 1. Inventário e preservação — concluída
- [x] Projeto, container, porta e persistência identificados.
- [x] HTML de referência aberto e preservado.
- [x] Backups preexistentes preservados.
- [x] Estado Git, commit-base e hashes registrados abaixo.
- [x] Contratos e autenticação do backend mapeados.

### 2. Mapeamento da referência — concluída
- [x] DOM, IDs, atributos `data-*`, comentários CARD/BIND e handlers analisados.
- [x] Os 146 IDs funcionais da referência foram preservados; foram removidos apenas os 7 IDs de controles demonstrativos (`btnDemo`, `demoNews`, `demoPause`, `demoPop`, `demoReset`, `demoSkip`, `demoTouch`).
- [x] Hosts dinâmicos adicionais foram criados para níveis, extremos, parâmetros e parciais PTAX.
- [x] Atributos `data-alert`, `data-copy`, `data-ext`, `data-level` e `data-vtc` são gerados pelos renderizadores JS quando aplicáveis.
- [x] Cards ligados a dados reais: viés/confluências, preço e histórico, níveis/toques, extremos, VTC/PTAX, parâmetros, juros, resumo, agenda e configurações.

### 3. Integração de dados reais — concluída
- [x] Estado principal servido por `/api/state`; histórico M1 real carregado (até 6.000 pontos).
- [x] Spot/basis/WDO estimado ligados à coleta, com timestamp, fonte e controle `confiavel`; atualmente spot, basis e estimado estão null, portanto não são apresentados como cotação atual.
- [x] DOL anterior ligado à Mesa do Dólar, mas permanece null enquanto o feed trouxer DOLF27 stale; o WDO mini 5802 foi rejeitado. DXY0855 permanece null/pendente até a vela exata de 08:50–08:55 BRT e cross-validation; nenhum valor aproximado ou de pregão anterior é exibido como atual. DI=13,649989315282562 ligado ao BCB SGS 12/4389; USDComercial=5780,75 é candle M5 16:55–17:00 BRT do pregão anterior com cross-check Yahoo; DiasDI=12 via calendário B3.
- [x] Níveis e preço estimado ficam indisponíveis sem DOL/spot confiáveis; extremos identificam explicitamente o contrato WDO mini. VTC usa somente PTAX oficial BCB + preço local confiável ou FRP0 manual; foi removida a importação de FRP0 da API pública não validada. Sem preço confiável, VTC permanece aguardando.
- [x] Score, drivers, grupos, concordância, Europa × México, juros e agenda ligados aos dados calculados/consultados pelo servidor.
- [x] Valores, timestamps e fontes exibidos pela interface são recebidos do backend; nenhum valor de referência/demo foi copiado como dado operacional.

### 4. Interface v2 — concluída
- [x] Layout, tokens, tipografia, cards, navegação, gráfico e identidade visual restaurados fielmente ao HTML de referência. A faixa `sourceStrip` e os ajustes visuais da proposta anterior foram removidos; ordem e spans dos 15 cards correspondem à referência.
- [x] Renderizadores separados em `static/charral-central-operacoes.js`.
- [x] Controles demonstrativos removidos; estados sem dados mostram indisponibilidade/aguardando.
- [x] Sem overflow nos cinco breakpoints. Correções técnicas mínimas usam `minmax(0,1fr)`, `min-width:0`, quebra de texto e contenção do glow decorativo; contagem de colunas, breakpoints, cores e fontes da referência permanecem preservados. Alvos de timeframe têm altura mínima 24 px.
- [x] Navegação inferior de 7 itens mantida em telas estreitas.
- [x] Auditoria de acessibilidade: texto principal 15,62–17,48:1; muted 6,90–7,72:1; faint 3,59:1 sobre superfície. O `--faint` abaixo de 4,5:1 foi preservado por exigência explícita de fidelidade de cor da referência. Os controles de switch mantêm trilho visual 38×21 px; wrapper clicável tem pelo menos 24 px.

### 5. Alertas, autenticação e configurações — concluída com testes externos pendentes
- [x] Login administrativo usa endpoint real e Basic Auth; não há senha demo hardcoded.
- [x] Leitura e gravação de configurações permanecem no backend; endpoint protegido por autenticação.
- [x] Endpoint, token e destino WhatsApp são mascarados em respostas ao navegador. Campo vazio mantém o destino já configurado; novo destino só é enviado quando preenchido.
- [x] Alertas, toast, preferências de toque, áudio/voz e histórico de toques ligados aos estados disponíveis.
- [x] Janela de suspensão por evento corrigida para terminar em até 5 minutos após o evento; antes, o backend mantinha suspensão até 30 minutos após. A agenda continua exibindo eventos passados por até 45 minutos.
- [x] Testes de acesso sem credenciais e senha inválida retornaram HTTP 401.
- [x] Login válido exercitado pela interface usando a credencial já configurada no container, sem imprimir nem persistir a senha no navegador; o campo é limpo após autenticação. Salvar configuração sem alterar valores foi confirmado por toast e leitura posterior.
- [ ] Não foi enviado WhatsApp de teste: requer confirmação explícita por envolver destinatário externo.

### 6. Verificação e entrega — concluída, exceto ações externas
- [x] `python -m py_compile app.py` e `node --check static/charral-central-operacoes.js`.
- [x] HTTP 200 em `/health`, `/`, `/charral-central-operacoes.js`, `/api/state` e `/api/parametros.json`.
- [x] Chrome headless: página conectada, 15 cards, zero controles demo e zero exceções JavaScript.
- [x] Breakpoints 1920×1080, 1366×768, 768×1024, 390×844 e 360×800; largura do documento não excede a área útil em nenhum dos cinco testes.
- [x] Interações verificadas: timeframe 1m→5m, pan/zoom/double-click do gráfico, crosshair/canvas, acordeão, drawer abrir/fechar, toggle de alerta, ticker pausa no hover e navegação.
- [x] Login real pela UI, GET/POST/GET de configuração idempotente e persistência confirmados; URL/destino mascarados, senha limpa do campo e nenhum segredo exibido.
- [x] Container `sischarral-app` saudável; volume persistente mantido; porta publicada apenas em `127.0.0.1:8091`.
- [x] Imagem anterior preservada como `sischarral-sischarral:rollback-20261210`.
- [x] `.dockerignore` atualizado para excluir `.env`, dados persistidos, backups e arquivos temporários do contexto de build.
- [x] Clipboard de parâmetro e resumo testado; TTS com stub do browser (pt-BR, alternância Ouvir resumo/Parar); AudioContext unlock no primeiro gesto e master sound default ON/toggle testados com stub; Wake Lock request/release/rearm após visibilitychange testado com stub. Áudio físico e Wake Lock em dispositivo real não foram exercitados. WhatsApp de teste não foi enviado: a chamada externa aguarda confirmação do usuário.
- [x] `vtc-local-only-qa.py`: store público legado rejeitado; sem preço confiável, FRP0 bloqueado; FRP0 manual e estimativa local com PTAX oficial aprovados em fixture isolada.
- [x] `reference-v2-qa.js`, `reference-v2-copy-tts-qa.js`, `reference-v2-config-ui-qa.js`, `reference-v2-accessibility-qa.js`, `reference-v2-wakelock-qa.js` e `reference-v2-audio-qa.js` executados; capturas `reference-v2-*.png` em `artifacts/homologacao/`.

## Contratos de backend verificados
- `GET /health`: saúde do serviço.
- `GET /api/state`: estado operacional, parâmetros, preço, histórico, agenda, níveis, VTC, toques e score.
- `GET /api/parametros.json`: os cinco parâmetros operacionais do dia.
- `GET /api/config`: protegido; retorna configuração pública mascarada.
- `POST /api/config/login`: valida senha administrativa.
- `POST /api/config`: protegido; persiste preferências e parâmetros.
- `POST /api/config/test-whatsapp`: protegido; não acionado nesta execução.
- `POST /api/bcb-flag`: alterna flag manual do BCB.
- `POST /api/params/refresh`: rejeita atualização manual fora da janela definida.

## Registro de execução
| Data/hora BRT | Etapa | Resultado | Evidência |
|---|---|---|---|
| 10/12/2026 | Aprovação | Plano aprovado | Execução local autorizada |
| 10/12/2026 | Implementação | Página, JS e integração já estavam parcialmente presentes ao retomar; preservados e completados | Backups mantidos |
| 10/12/2026 | Correções | Breakpoints móveis, janela de suspensão e mascaramento de destino WhatsApp corrigidos | Chrome/CDP, testes HTTP e teste unitário sintético |
| 10/12/2026 | Build | Serviço local reconstruído e reiniciado | Container saudável; porta 8091 |
| 10/12/2026 | Verificação | Critérios locais aprovados | 0 exceções JS; sem overflow nos 5 breakpoints |

## Estado final
**Implementação local concluída e homologada.** Login e gravação de configuração idempotente testados. Pendências: áudio físico/TTS em dispositivo e envio WhatsApp (ação externa que não foi disparada). Gate de dados segue bloqueado para preço/níveis/VTC enquanto DOL cheio e spot atual não forem validados. Nenhuma alteração foi publicada no VPS.

## Estado Git e integridade
- Commit-base: `f45b643` (alterações locais não commitadas).
- Hash SHA-256 da referência: `4AB6584A4070DFA8F7CD139CF8F3C4765F735E6FF3997039E3FECD125567264E`.
- Hash SHA-256 de `app.py`: `69FEC5E0B305F3DE5CB2F3A6B154E6F8C78610ACCA40A924A1A2DEF1517B9BF7`.
- Hash SHA-256 de `static/index.html`: `D641321278F47DE8BE8F58C25622285A9A54FBC521F2FE2AAF94661D3FB829FA`.
- Hash SHA-256 de `static/charral-central-operacoes.js`: `1000D18EEB2161DCF00DE44B93EDDE0F4839AFBCFD08D1B9611E49C634902BFC`.
- Hash SHA-256 de `static/index.html.bak-central-v2-20261210`: `79EDB1B370F56F3755521C7F9E762A9B72048D8C372AEE5BC002BFB484561D22`.
- Hash SHA-256 de `app.py.bak-central-v2-20261210`: `BF39F50EB1252C526A2484D6441ECB15ACB58E255D85F93F2C370E56C3E19BE0`.
- `Dockerfile`, `docker-compose.yml`, HTML de referência e backups preexistentes não foram alterados. Backup adicional antes da correção VTC: `app.py.bak-vtc-local-only-20261211-014754`, SHA-256 `DE80C437B24ED7C05D57BFFF3B4383FA0777742A860B9509AF8AAAE916A9A066`.
