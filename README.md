# CBERS-4A Recorte e Mosaico — plugin para QGIS

Plugin que busca imagens **CBERS-4A WPM fusionadas (RGB, 2 m)** no catálogo STAC
do INPE, **recorta pelo seu polígono**, **mosaica** as cenas e grava um **GeoTIFF**, lendo só a
parte de cada cena que cobre o polígono (cada cena inteira tem ~5,9 GB).

**Plugin independente; não é um produto oficial do INPE. Usa dados públicos do INPE (CC BY 4.0).**
Dados: INPE — CBERS-4A/WPM, coleção `CB4A-WPM-PCA-FUSED-1`. Cite o INPE ao usar as imagens.

## Plugins relacionados

Há outros plugins para imagens CBERS-4A no QGIS, como o **CBERS-4A WPM Explorer** (LAPIG) e o
**CBERS AutoSelect**. Este plugin tem outro foco: **recorta as cenas pelo seu polígono e monta o
mosaico de várias cenas** num único GeoTIFF, lendo só a parte necessária de cada cena.

## Requisitos

- QGIS 3.34 (testado no 3.34.8 LTR, Windows). Versões mais novas, inclusive o QGIS 4, não foram
  testadas.
- Internet. Nada a instalar além do QGIS.

## Instalação

**Por arquivo zip:** *Complementos › Gerenciar e instalar complementos › Instalar a partir de
ZIP*, escolha `cbers4a_recorte_mosaico-0.1.0.zip` e clique em *Instalar complemento*.

## Como usar a janela

Clique no botão **CBERS-4A Recorte e Mosaico** da barra de complementos. A janela não trava o QGIS.

1. **Polígono:** escolha uma camada de polígonos do projeto (shapefile, GeoPackage, KML/KMZ ou
   camada desenhada). Marque *Só feições selecionadas* se quiser usar só a seleção.
2. **Datas e nuvem máxima:** período (a coleção começa em 02/03/2023) e a nuvem máxima.
3. **Buscar cenas:** o plugin busca as cenas do período que tocam o polígono, lê a área com
   imagem de cada uma e **marca automaticamente o menor número de cenas que cobre o polígono**
   (primeiro a de maior área; depois a que mais acrescenta; empate: a mais recente). A lista
   mostra data, órbita/ponto, nuvem, cobertura e a miniatura. Marque ou desmarque à vontade.
4. **Resolução:** 2 m (original), 4 m ou 8 m. Cada opção mostra o volume e o tempo estimados das
   cenas marcadas.
5. **Referencial:** SIRGAS 2000 (padrão) ou WGS 84. **Saída:** vazia = camada temporária.
6. **Executar.** Se o tempo estimado passar de 2 minutos, o plugin pergunta antes, mostrando
   volume, tempo, cenas e datas. Durante a execução há barra de progresso, tempo restante e
   *Cancelar*. No fim, a camada entra no projeto e a janela informa a % do polígono sem imagem.

## Uso pelo Processing

*Caixa de Ferramentas › CBERS-4A Recorte e Mosaico › Recortar e mosaicar cenas*
(`cbers:recortar_mosaicar`), também no Modelador, em lote e em `processing.run`:

```python
processing.run("cbers:recortar_mosaicar", {
    "INPUT": "C:/dados/area.shp",
    "DATA_INICIAL": "2026-09-01", "DATA_FINAL": "2026-10-31",
    "NUVEM_MAXIMA": 100, "RESOLUCAO": 2,  # 0 = 2 m, 1 = 4 m, 2 = 8 m
    "REFERENCIAL": 0,                     # 0 = SIRGAS 2000, 1 = WGS 84
    "APENAS_ESTIMAR": False,
    "OUTPUT": "C:/dados/mosaico.tif",
})
```

- **Apenas estimar:** só registra no log as cenas, datas, volume e tempo; não baixa nada.
- **Avançados:** *IDs das cenas* (substituem a seleção automática) e *Volume máximo (GB)*
  (0 = sem limite; acima dele o algoritmo recusa).
- O log lista cada cena usada (data, órbita/ponto, nuvem, cobertura, ID), o volume e o tempo
  estimados e, no fim, a % sem imagem dentro do polígono.

## O que fica registrado no GeoTIFF

Num EIA a data da imagem é obrigatória. O arquivo leva nos metadados: `CBERS_CENAS` (IDs),
`CBERS_DATAS` (AAAA-MM-DD, na mesma ordem), `CBERS_FONTE` (citação do INPE),
`CBERS_RESOLUCAO_M` e uma descrição legível (`TIFFTAG_IMAGEDESCRIPTION`). Veja em
*Propriedades da camada › Informações* ou com `gdalinfo`.

## Avisos e limitações da versão 0.1

- **Só RGB (vermelho, verde, azul), sem infravermelho:** não permite NDVI.
- **Nuvem:** vem da DGI/INPE, é da **cena inteira** (não do seu polígono) e em degraus de 10 %.
  Cena sem informação de nuvem não é descartada. Se a DGI não responder, o plugin segue sem
  filtro e avisa.
- **Área com imagem:** lida de uma versão reduzida da cena (~128 m; mais fina para polígonos
  pequenos). Serve para escolher cenas e estimar a cobertura; o recorte final é exato.
- **Volume:** a estimativa soma todas as cenas marcadas, mesmo onde uma cobre a outra, porque o
  GDAL lê os blocos de todas. O tempo é aproximado (0,5 MB/s, medido no servidor do INPE).
- **Recorte:** um pixel entra se o seu **centro** estiver dentro do polígono; a área recortada
  difere levemente da do polígono. Onde as cenas se sobrepõem, vale a mais recente.
- **4 m e 8 m:** leem as versões reduzidas da cena; os pixels podem ficar deslocados em até
  ~1 pixel. Em 2 m, sem reprojeção, a saída fica alinhada à grade original.
- **SIRGAS 2000:** só troca o rótulo do sistema de coordenadas (UTM do mesmo fuso), sem
  reamostrar; a diferença para o WGS 84 é inferior a 1 m, bem abaixo da precisão de
  posicionamento da imagem.
- **% sem imagem:** a faixa de 1 pixel do contorno do polígono fica fora da conta (ali o recorte
  pode zerar pixels que têm imagem). Em mosaicos grandes (mais de 2048 pixels de lado), a conta é
  feita numa versão reduzida do próprio arquivo, para não carregar tudo na memória. Um resultado
  todo sem imagem é apagado e vira erro.
- **Cancelar na fase final:** depois do download, o plugin monta as versões reduzidas (pirâmides)
  do arquivo de saída; nessa fase o *Cancelar* não age, e em saídas grandes ela pode levar alguns
  minutos.
- **Polígono de entrada:** shapefile com datum antigo (SAD69, Córrego Alegre) é transformado;
  coordenadas em graus com `.prj` projetado, ou polígono fora da área da coleção, param com
  mensagem clara; KML/KMZ usa os polígonos de todas as pastas; geometrias inválidas são
  corrigidas com aviso.
- **Shapefile sem `.prj`:** o erro claro ("a camada não tem sistema de coordenadas definido")
  só aparece se o QGIS deixar o SRC da camada indefinido. Se em *Configurações › Opções › SRC*
  a opção para camadas sem SRC estiver para usar o SRC do projeto ou um SRC padrão, a camada
  chega ao plugin com esse SRC e o plugin não tem como perceber. Defina o SRC da camada antes.
- **Proxy:** a busca usa a rede do QGIS (respeita o proxy configurado); a leitura das imagens
  usa o GDAL, ao qual o plugin repassa só um proxy definido explicitamente no QGIS (endereço e
  porta); o proxy do sistema não é repassado.

## Licença

Distribuído sob a licença **GNU General Public License, versão 2 ou posterior (GPL-2.0-or-later)**.

## Problemas e sugestões

Abra uma *issue* em <https://github.com/ayronnzago/CBERS/issues>. Se possível, informe a versão
do QGIS, o período, a resolução e a mensagem do log.
