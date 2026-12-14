# CBCC 3.15.88 交付层审计：原生 HTML 工作台、双 Excel、ZIP 与关闭回执

审计日期：2026-12-14。对象：`~/.local/.sys/.v2/ws/cbcc/baseline-src/runtime/`（工作副本 `~/.local/.sys/.v2/ws/cbcc/.work/deliv/plugin/`，未修改任何源文件）。
依据：PRD `01_完整详细PRD.md` F08、§4.1–4.3；规格 `03_完整工程施工规格与验收.md` §6.1–6.5、附录C；`references/FULL_DELIVERY_CONTRACT.md`、`references/FULL_DELIVERY_FILE_EXPORT.md`；偏离对照 `06_…` F08/I03；技术关闭 `03_正式技术关闭/REPORT.md`。

文中路径以插件根为基准（`skills/cross-border-commerce-creative/...`，下文简写 `S/` = `skills/cross-border-commerce-creative/`）。

## 0. 环境与公共准备

- Node 22.11.0（`.work/node`），Python 3.9.6（无 openpyxl，按要求未安装任何包）。
- 浏览器项：使用本机已安装的 Google Chrome 158 headless，经 DevTools 协议（Node 22 内置 WebSocket）驱动；启动参数含 `--proxy-server=127.0.0.1:9`、`--disable-background-networking` 等，只打开 `file://`，没有任何内容外发。驱动脚本：`.work/deliv/gen/cdp.mjs`、`b1.mjs`–`b3.mjs`。
- 夹具（全部用插件自带 `--init` / `--register` 入口登记；模拟商品，非真实商业数据）：
  - fx1：1 个 target 范围（S-MY-SHP / ms-MY）；6 份 business 原稿（总览+定稿、真值、市场、价格、策略、策展）；图形 W-STORE-01（adopted）、W-STORE-02（**rejected**）；影片 V-SOCIAL-01（2 镜，surface=social）；`OPERATIONS/经营测算.json`（含 43 示例、未知税费、CTR 分母 0/未知、成本未知）；Listing 编辑表与建议。
  - fx2 = fx1 + Listing 原稿（GQ 表）、上架精选 CSV 与视觉合同、主图 W-GAL-01（pdp-gallery）、RACE、广告原稿。
  - fx3 = fx2 + 一份含 CRLF、`&<>"'`、`</code></pre><script>` 与围栏伪标题的原稿。
  - fx4 = fx2 + 一份新业务域原稿（affiliate）。
  - fx1/fx2/fx3/fx4 均以 `--full --archive … --close` 实际得到 `technicalClosure=accepted`、正式 ZIP。

公共命令（下文各复现步骤默认已执行）：

```bash
export PATH=~/.local/.sys/.v2/ws/cbcc/.work/node/bin:$PATH TMPDIR=~/.local/.sys/.v2/ws/cbcc/.work/tmp PYTHONDONTWRITEBYTECODE=1
D=~/.local/.sys/.v2/ws/cbcc/.work/deliv; R=$D/plugin/skills/cross-border-commerce-creative
cd $D && mkdir -p snap
for fx in fx1 fx2; do
  rm -rf $fx && python3 -B gen/make_$fx.py $fx >/dev/null
  node $R/scripts/build-workspace.mjs $D/$fx/project --init $D/$fx/in/scopes.json >/dev/null
  node $R/scripts/build-workspace.mjs $D/$fx/project --register $D/$fx/in/batch1.json >/dev/null
  mkdir -p $D/$fx/out && node $R/scripts/build-workspace.mjs $D/$fx/project --full --archive $D/$fx/out/FULL.zip --close > $D/$fx/run1.out 2> $D/$fx/run1.err; echo "$fx exit=$?"
  python3 gen/rcpt.py $D/$fx/run1.out | sed -n '1,6p'
  rm -rf snap/$fx-published && cp -R $fx snap/$fx-published
done
```

实际输出（fx1；fx2 相同）：

```
fx1 exit=0
ok = True
chain_status = accepted
technicalClosure = accepted
professionalClosure = not_evaluated
archiveStatus = published
fileExportState = formal_archive
```

## 1. 发现汇总

| ID | 严重度 | 状态 | 一句话 |
|---|---|---|---|
| DL-01 | P2 | CONFIRMED | 工作台 HTML 生成失败时 CLI 抛异常：无回执 JSON；`--partial` 已写出缺 HTML 的 `.interim.zip` 却退出 1 且不报告 |
| DL-02 | P2 | CONFIRMED | `DELIVERY_CHAIN_RECEIPT.json` 顶层 `ok:true/chain_status:accepted` 与 `technicalClosure:pending` 并存（含归档失败）；CLI `chain_receipt` 指向另一份无 technicalClosure 的同名文件 |
| DL-03 | P2 | CONFIRMED | 统计把未采用作品计入图形/影片/详情件数与导演/中/英稿份数；“媒体未生成”也列未采用作品 |
| DL-04 | P2 | CONFIRMED | 新业务域（如联盟推广）一律落到“依据与交付 › 历史原稿与附录”，作者声明的分组被丢弃 |
| DL-05 | P2 | CONFIRMED | `compare_listing_workbook.py` 只承认 `sale_price_myr` 为变体售价，非 MYR/通用 price 列的回传价格无法确认 |
| DL-06 | P3 | CONFIRMED | 社媒/广告等用途的影片被放进“图形与其他作品”，“影片”二级只收商品影片 |
| DL-07 | P3 | CONFIRMED | 全局搜索不匹配作品用途、SKU、语种 |
| DL-08 | P3 | CONFIRMED | 完整项目的 `--partial` 导出被写成“仍有待完成内容”；状态文档与代码取值不符 |
| DL-09 | P3 | CONFIRMED | 按文档推荐的复合原稿登记模型稿，复制结果带章节标题与 `{#id}` 锚点 |
| DL-10 | P3 | CONFIRMED | 工作台“依据与交付”无技术回执、无 technicalClosure/professionalClosure |
| DL-11 | P3 | CONFIRMED | `FULL_DELIVERY_CONTRACT.md` §2 的五组名称/成员/自定义分组与 PRD 4.1 和代码不一致 |
| DL-12 | P3 | CONFIRMED | LISTING_SELECTED 副本目录名多出 `--<16位哈希>`，与文档路径规则不符 |
| DL-13 | P3 | CONFIRMED | Listing 工作簿说明页范围行缺少语种（读不存在的 `scope.locale`） |
| DL-14 | P3 | CONFIRMED | 交付 ZIP 内回执与交付说明写入本机绝对路径（解包重建后唯一差异） |

无 P0/P1。

---

## 2. 发现详情

### DL-01 HTML 生成失败时 CLI 崩溃、无回执；`--partial` 静默产出缺 HTML 的中间包

- **严重度**：P2
- **条款**：PRD F08（01:85，CLI 回执表达 technicalClosure）；`FULL_DELIVERY_FILE_EXPORT.md:108`「验收失败时保留当前可用文件和精确续跑回执」；`FULL_DELIVERY_CONTRACT.md:114`「文件失败只影响对应文件」；CLI 自身约定 `--partial` 产出阶段包即退出 0（`S/scripts/build-workspace.mjs:244`）。
- **位置**：`S/scripts/build-workspace.mjs:237-239`（`produceFullDelivery` 返回后 `result.path` 为 null 即 `throw`）；生产器侧 `S/references/file-production.mjs:3358`（首轮 `writeWorkspace` 的 try/catch）与 `:3393-3398`（刷新轮）已把 HTML 失败记为 issue 并继续写归档。
- **现象**：作者可编辑的 `LISTING_SELECTED/LISTING_SELECTION.csv` 出现一行重复选择时，`indexedWorkspace` 抛 `duplicate actual selection identity`。生产器把它记为 workspace issue，照常写 FILE_DELIVERY.md、DELIVERY_CHAIN_RECEIPT.json，并在 `--partial` 下写出 51 项、**不含 `BUSINESS_READER_CN.html`** 的 `FULL.interim.zip`；随后 build-workspace.mjs:239 抛错，stdout 没有 `---CBCC_RECEIPT---`（无 technicalClosure、issues、续跑项），以栈追踪退出 1。`--close` 同样无回执。项目中上一次的 HTML 原样留存（已陈旧）。
- **复现**：

```bash
rm -rf $D/sH2 && cp -R $D/snap/fx2-published $D/sH2 && rm -rf $D/sH2/out && mkdir $D/sH2/out && P=$D/sH2/project
python3 -c "p='$P/LISTING_SELECTED/LISTING_SELECTION.csv';l=open(p,encoding='utf-8').read().splitlines(True);open(p,'w',encoding='utf-8').write(''.join(l+[l[1]]))"
node $R/scripts/build-workspace.mjs $P --full --archive $D/sH2/out/FULL.zip --partial > $D/sH2/h.out 2> $D/sH2/h.err; echo "exit=$?"
grep -c CBCC_RECEIPT $D/sH2/h.out; sed -n 1,4p $D/sH2/h.err; grep -n '^Error' $D/sH2/h.err; ls -la $D/sH2/out
python3 -I -c "import zipfile;z=zipfile.ZipFile('$D/sH2/out/FULL.interim.zip');n=z.namelist();print('entries',len(n),'has BUSINESS_READER_CN.html:','BUSINESS_READER_CN.html' in n);print([l for l in z.read('FILE_DELIVERY.md').decode().splitlines() if 'duplicate actual selection identity' in l][:1])"
```

- **状态**：CONFIRMED。实际输出：

```
exit=1
0
file:///Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/plugin/skills/cross-border-commerce-creative/scripts/build-workspace.mjs:239
if(!workspaceStat?.isFile()||workspaceStat.size<=0)throw Error('workspace generation did not produce readable HTML');
                                                         ^
5:Error: workspace generation did not produce readable HTML
-rw-r--r--   1 cc  staff  60596 Dec 14 01:21 FULL.interim.zip
entries 51 has BUSINESS_READER_CN.html: False
['- workspace · BUSINESS_READER_CN.html：duplicate actual selection identity: SEL-01']
```

（同一项目改用 `--close`：`exit=1`，stdout 中 `CBCC_RECEIPT` 行数 0，项目根 DELIVERY_CHAIN_RECEIPT.json 为 `technicalClosure: pending`。）

### DL-02 关闭回执内成功字段与 technicalClosure 矛盾；CLI 指向另一份同名回执

- **严重度**：P2
- **条款**：PRD F08（01:85）「实际CLI与ZIP内`DELIVERY_CHAIN_RECEIPT.json`使用同一`technicalClosure`……归档失败时技术状态不冒称成功」；偏离对照 06:14（F08/I03 声称 CLI 与 ZIP 状态已统一）。
- **位置**：`S/references/file-production.mjs:3414`（`receiptContent` 以 `...chainResult` 原样带入校验器的 `ok`、`chain_status`，再追加 `technicalClosure`）；`S/scripts/build-workspace.mjs:213,224,242`（CLI 回执字段 `chain_receipt` 指向 `.cbcc-tools/DELIVERY_CHAIN_RECEIPT.json`，那是校验器原始输出）；`S/references/file-production.mjs:3441`（交付说明写「主链技术验收：accepted」）。
- **现象**：technicalClosure 在 CLI 与 ZIP 之间确实一致（已核对 published/revision/interim/归档失败四种情形）。但凡是“主链通过而关闭未通过”的情形（作者稿未齐、归档失败），项目根与 ZIP 内的 `DELIVERY_CHAIN_RECEIPT.json` 顶层仍为 `"ok": true, "chain_status": "accepted"`，只有 `technicalClosure` 为 `pending`；CLI 顶层为 `ok:false`。CLI 报告的 `chain_receipt` 文件根本没有 `technicalClosure/professionalClosure` 字段且同样 `ok:true`。读取回执 `ok` 的消费者会把未关闭（含归档失败）判为成功。
- **复现**：

```bash
# a) 作者稿未齐（给影片注入 pending），主链通过
rm -rf $D/sP && cp -R $D/snap/fx1-published $D/sP && rm -rf $D/sP/out && mkdir $D/sP/out && P=$D/sP/project
python3 -I - "$P/ASSET_MANIFEST.csv" <<'EOF'
import csv,sys,io
p=sys.argv[1];rows=list(csv.DictReader(open(p,encoding='utf-8',newline='')));cols=list(rows[0].keys())
for r in rows:
    if r['work_id']=='V-SOCIAL-01': r['pending']='第二镜仍待补拍摄条件（审计注入）'
f=io.StringIO(newline='');w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows);open(p,'w',encoding='utf-8',newline='').write(f.getvalue())
EOF
node $R/scripts/build-workspace.mjs $P --full --archive $D/sP/out/FULL.zip --close > $D/sP/p.out 2> $D/sP/p.err; echo "exit=$?"
python3 $D/gen/rcpt.py $D/sP/p.out | sed -n '1,4p;11p'
python3 -I -c "import json;a=json.load(open('$P/.cbcc-tools/DELIVERY_CHAIN_RECEIPT.json'));b=json.load(open('$P/DELIVERY_CHAIN_RECEIPT.json'));print('chain_receipt file: ok=',a['ok'],'technicalClosure=',a.get('technicalClosure','<absent>'));print('root receipt: ok=',b['ok'],'chain_status=',b['chain_status'],'technicalClosure=',b['technicalClosure'])"
node $R/scripts/build-workspace.mjs $P --full --archive $D/sP/out/FULL.zip --partial > $D/sP/q.out 2> $D/sP/q.err; echo "partial exit=$?"
python3 -I -c "import zipfile,json;b=json.loads(zipfile.ZipFile('$D/sP/out/FULL.interim.zip').read('DELIVERY_CHAIN_RECEIPT.json'));print('ZIP receipt: ok=',b['ok'],'chain_status=',b['chain_status'],'technicalClosure=',b['technicalClosure'])"
# b) 归档失败（非 .zip 目标）
rm -rf $D/sA && cp -R $D/snap/fx1-published $D/sA && P=$D/sA/project
node $R/scripts/build-workspace.mjs $P --full --archive $D/sA/out/FULL.tar --close > $D/sA/A.out 2> $D/sA/A.err; echo "exit=$?"
python3 -I -c "import json;b=json.load(open('$P/DELIVERY_CHAIN_RECEIPT.json'));print('archive-failed root receipt: ok=',b['ok'],'chain_status=',b['chain_status'],'technicalClosure=',b['technicalClosure'])"
grep -n '主链技术验收' $P/FILE_DELIVERY.md
```

- **状态**：CONFIRMED。实际输出：

```
exit=1
ok = False
chain_status = accepted
technicalClosure = pending
professionalClosure = not_evaluated
chain_receipt = /Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/sP/project/.cbcc-tools/DELIVERY_CHAIN_RECEIPT.json
chain_receipt file: ok= True technicalClosure= <absent>
root receipt: ok= True chain_status= accepted technicalClosure= pending
partial exit=0
ZIP receipt: ok= True chain_status= accepted technicalClosure= pending
exit=1
archive-failed root receipt: ok= True chain_status= accepted technicalClosure= pending
10:- 主链技术验收：accepted
```

（CLI 同次输出 `ok = False`、`archiveStatus = failed`；即 CLI 与回执的 `ok` 相反。）

### DL-03 统计把未采用作品计入作品件数与制作稿份数

- **严重度**：P2
- **条款**：PRD §4.3（01:128-130，统计定义与“15 图形 + 3 影片 + 1 详情 = 19 件 / 45 份”假例）；PRD F03（01:65）「未采用灵感、采用待稿、独立完整作品、真实媒体及发布分开」；`FULL_DELIVERY_CONTRACT.md:58`「全集……包含非精选、待稿、延期、拒绝和合并记录，状态及计数明确区分」；规格 §6.2（03:235）「总览、集合和最终回复使用同一统计对象」。
- **位置**：`S/references/file-production.mjs:1627`（所有 `record_kind=work` 不分 `production_decision` 进入 `stats.works`，1628 的 roles 同样）；`:349`（`static/video/detail` 与 `director/cn/en` 等计数不按状态过滤，只有 `adopted` 单列）；`:3345`（`mediaNotGenerated` 不排除未采用作品）。代码对 deferred/merged 的处理相同（CODE_READ），rejected 已实测。
- **现象**：fx1 只有 1 件采用的店铺横幅和 1 件 rejected 备选：总览“实际成果统计”与 CLI `statistics` 均为「图形（件）2；图形导演/中文/英文稿 2/2/2」；FILE_DELIVERY.md「实际媒体：未生成：W-STORE-01、W-STORE-02、V-SOCIAL-01」。统计函数对 PRD 假例本身计算正确（19 件、45 份），但同一假例加入 2 件 rejected 候选后变为图形 17、导演/中/英各 17。
- **复现**：

```bash
python3 $D/gen/rcpt.py $D/snap/fx1-published/run1.out | grep '^statistics'
grep -n '实际媒体' $D/snap/fx1-published/project/FILE_DELIVERY.md
node $D/gen/stats_example.mjs $R/references/file-production.mjs   # 从模块源码原样取出 summarizeWorkspace 计算 PRD 假例
```

- **状态**：CONFIRMED。实际输出（statistics 行为节选）：

```
statistics {'works': 3, 'adopted': 2, 'static': 2, 'video': 1, 'detail': 0, ... 'director': 2, 'cn': 2, 'en': 2, ...}
13:- 实际媒体：未生成：W-STORE-01、W-STORE-02、V-SOCIAL-01
{"works":19,"static":15,"video":3,"detail":1,"screens":4,"screenNew":1,"screenReuse":2,"screenText":1,"director":15,"cn":15,"en":15,"filmDirector":3,"shots":6}
with 2 rejected: {"works":21,"adopted":19,"static":17,"director":17,"cn":17,"en":17}
```

### DL-04 新业务域被归入“依据与交付 › 历史原稿与附录”，作者分组被丢弃

- **严重度**：P2
- **条款**：规格 §6.1（03:229）「未知分类按真实父业务归组，附录/历史特殊原稿归实际父页或依据与交付」；`FULL_DELIVERY_CONTRACT.md:45`「实际新主题直接填写自己的 `data-domain`、`data-group`」；`FULL_DELIVERY_FILE_EXPORT.md:110`「新域/自定义组按实际出现」。
- **位置**：`S/references/file-production.mjs:1690-1697`（`addBusinessPage` 的 `data.group` 只取固定 `businessSections`，忽略 `presentation.group`）；`:336`（`navigationOf` 未知域回落到 `evidence` / `历史原稿与附录`）。
- **现象**：fx4 新增 adopted business 原稿 B-AFFIL（role/domain=`affiliate`，`presentation.group=增长与运营`），正式构建 accepted，但页面位于“依据与交付”组的“历史原稿与附录”集合——当前采用的经营原稿被标成历史/附录，读者在“增长与运营”中找不到。
- **复现**：

```bash
cd $D && rm -rf fx4 && cp -R snap/fx2-published fx4 && rm -rf fx4/out && mkdir fx4/out && mkdir -p fx4/project/GROWTH
printf '# 联盟推广 {#affiliate}\n\n模拟：联盟推广佣金方案与素材承接（夹具，非真实数据）。\n' > fx4/project/GROWTH/AFFILIATE.md
python3 -c "import json;open('fx4/in/batch2.json','w',encoding='utf-8').write(json.dumps({'records':[{'work_id':'B-AFFIL','record_kind':'business','title':'联盟推广','professional':'affiliate','authoring_revision':'1','production_decision':'adopted','scope_ids':['S-MY-SHP'],'target_locales':['ms-MY'],'original_paths':[{'role':'affiliate','path':'GROWTH/AFFILIATE.md'}],'presentation':{'domain':'affiliate','group':'增长与运营'}}]},ensure_ascii=False))"
node $R/scripts/build-workspace.mjs $D/fx4/project --register $D/fx4/in/batch2.json >/dev/null
node $R/scripts/build-workspace.mjs $D/fx4/project --full --archive $D/fx4/out/FULL.zip --close > $D/fx4/run1.out 2> $D/fx4/run1.err; echo "exit=$?"; tail -1 $D/fx4/run1.err
python3 -I gen/html_pages.py $D/fx4/project/BUSINESS_READER_CN.html | grep -E '联盟|affiliate'
```

- **状态**：CONFIRMED。实际输出：

```
exit=0
workspace ready: /Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/fx4/project/BUSINESS_READER_CN.html (246551 bytes); accepted; archive=published
ROOT view-eac154072df59f7b4db2 |title= 联盟推广 |domain= affiliate |group= 依据与交付 |nav-group= evidence |col= 历史原稿与附录
```

### DL-05 工作簿回传比较只承认 `sale_price_myr` 为变体售价

- **严重度**：P2
- **条款**：PRD F01（01:47-51，多市场/多平台，示例含阿联酋）；`FULL_DELIVERY_FILE_EXPORT.md:96-98`（三方比较后 `--confirm` 回写；“多变体各自使用自己的交易数据”）；`references/20-work-production-batches.md:54`（`LISTING_VARIANTS.csv` 使用“相应实际字段”，未规定 MYR 列）；生成的 Listing 工作簿说明页「变体表独立填写真实变体价格和库存」。
- **位置**：`S/scripts/compare_listing_workbook.py:89-97`（变体可编辑字段固定为 `gtin, variant_label, quantity_per_unit, sale_price_myr, sale_currency, stock, warehouse`）、`:105`（AMOUNTS）、`:192`（单变体价格同步只映射 `sale_price_myr`）。
- **现象**：商家在回传工作簿的 LISTING_VARIANTS 填写 `price=42.00, stock=100, weight_kg=0.35`：只有 stock 生成带 `confirmation_id` 的 proposal；price 与 weight_kg 进入 `fields_for_review`，无法 `--confirm`，项目模式因此退出 1。任何非 MYR 市场（如 `sale_price_aed`）或通用 `price` 列的变体价格都无法通过该工具确认回写。
- **复现**（本机无 openpyxl，且禁止安装；用 harness 仅替换 `read_sheet` 为读取同名 CSV，其余模块代码原样执行）：

```bash
rm -rf $D/cmp && mkdir -p $D/cmp/baseline $D/cmp/returned && cp $D/snap/fx2-published/project/LISTING_*.csv $D/cmp/baseline/ && cp $D/cmp/baseline/LISTING_EDITOR.csv $D/cmp/returned/
printf 'scope,locale,merchant_sku,price,stock,weight_kg\nS-MY-SHP,ms-MY,0012-SLV,42.00,100,0.35\n' > $D/cmp/returned/LISTING_VARIANTS.csv
cd $D && python3 -I -B gen/cmp_harness.py $R/scripts/compare_listing_workbook.py cmp/baseline snap/fx2-published/project cmp/returned
```

- **状态**：CONFIRMED（逻辑层）；openpyxl 读取路径 NOT_RUN（无 openpyxl）。实际输出（节选）：

```
"proposals": [ { ... "field": "stock", ... "returned": "100", "operation": "update", "confirmation_id": "2e27b541..." } ],
"fields_for_review": [
  { ... "field": "price", "baseline": "", "current": "", "returned": "42.00", "operation": "update" },
  { ... "field": "weight_kg", "baseline": "", "current": "", "returned": "0.35", "operation": "update" } ]
```

### DL-06 非商品影片被归入“图形与其他作品”，“影片”二级缺失

- **严重度**：P3
- **条款**：PRD §4.1（01:118，“创意与作品”二级：原创策展；全部作品；图形；影片……）；`FULL_DELIVERY_CONTRACT.md:71`「全部图形集中同一 `still` 工作台……实际影片集中 `video` 工作台」。
- **位置**：`S/references/file-production.mjs:1650,1654`（`creativeRootFor` 先按 surface 归到“社媒作品/广告作品…”，只有无特殊 surface 的影片才是“商品影片”）；`:334`（creative 根除“商品详情/商品影片”外一律放入集合“图形与其他作品”）。
- **现象**：fx3 唯一影片 V-SOCIAL-01（surface=social）在导航中位于“创意与作品 › 图形与其他作品 › 社媒作品”，导航中没有“影片”入口。
- **复现**：

```bash
cd $D/gen && node b1.mjs $D/fx3/project/BUSINESS_READER_CN.html $D/shots 2>&1 | grep 'DESKTOP nav tree'
```

（fx3 由 fx2 快照加一份原稿得到：`cp -R snap/fx2-published fx3`，写 `RESEARCH/NASTY.md`，`--register fx3/in/batch2.json` 后 `--full --archive … --close`，见 DL-09 前置。）

- **状态**：CONFIRMED（headless Chrome；截图 `.work/deliv/shots/desktop.png`）。实际输出：

```
DESKTOP nav tree: [...,{"group":"创意与作品","items":[{"collection":"图形与其他作品","links":["店铺视觉2","社媒作品1","商品视觉1"]},"原创策展与作品发展","全部作品4"]},...]
```

### DL-07 全局搜索不匹配用途、SKU、语种

- **严重度**：P3
- **条款**：PRD §4.2（01:126）「搜索匹配作品标题、用途、SKU、语种、正文标题」。
- **位置**：`S/references/file-production.mjs:596`（`search()` 只比对页标题 `name(p)`、可见原稿正文与 Listing 字段文本）；`:437`（作品目录内 `textOf` 含用途但不含 SKU/语种）。
- **现象**：搜索 W-GAL-01 的登记用途「商品页首图」0 结果；搜索 SKU「SKU-MUG-350」0 结果；「ms-MY」只命中正文中恰好写有该字串的 2 处，不按作品登记语种命中。
- **复现**：`cd $D/gen && node b1.mjs $D/fx3/project/BUSINESS_READER_CN.html $D/shots 2>&1 | grep '^search'`
- **状态**：CONFIRMED（headless Chrome）。实际输出：

```
search "单手开合店铺横幅" -> 1 results ["单手开合店铺横幅"]
search "商品页首图" -> 0 results []
search "SKU-MUG-350" -> 0 results []
search "ms-MY" -> 2 results ["项目总览 · 项目摘要杯（审计夹具，非真实商品）。目标为 Shopee 马来西亚","商品页文案 · 商品页文案d: L-MY-01\nscope: S-MY-SHP\n"]
```

### DL-08 完整项目的中间导出被标为“仍有待完成内容”；状态文档与代码不符

- **严重度**：P3
- **条款**：PRD F08（01:85）原稿/媒体/发布/外部状态“分别如实表达”；`FULL_DELIVERY_FILE_EXPORT.md:36`（`interim` 为用户要求的中间导出；`partial` 表示“仍有缺稿或文件事项”；`incomplete` 表示“没有生成包（例如未请求归档）”）。
- **位置**：`S/references/file-production.mjs:3547-3549`（interim 被映射为 `deliveryStatus=partial`）；`:3430`（interim 说明固定为“仍有待完成内容”）；`:1624`（HTML 对 partial 显示“仍有待完成项”）。
- **现象**：fx1 已全部完成（technicalClosure=accepted、无 issue），执行 `--partial`：`deliveryStatus=partial`，FILE_DELIVERY.md「仍有待完成内容」，HTML「当前可用内容包（仍有待完成项）」，同一文件又写「当前没有待补的采用作品」「下一步：无」。另：未请求归档时实际返回 `archiveStatus=not_requested`、`deliveryStatus=ready`（文档称 incomplete，且未列 ready/not_requested）；`deliveryStatus` 从不取文档列出的 `interim`。
- **复现**：

```bash
rm -rf $D/sD && cp -R $D/snap/fx1-published $D/sD && P=$D/sD/project
node $R/scripts/build-workspace.mjs $P --full --archive $D/sD/out/FULL.zip --partial > $D/sD/F.out 2> $D/sD/F.err; echo "exit=$?"
python3 $D/gen/rcpt.py $D/sD/F.out | sed -n '1,7p'
python3 -I -c "import zipfile,re;z=zipfile.ZipFile('$D/sD/out/FULL.interim.zip');print([l for l in z.read('FILE_DELIVERY.md').decode().splitlines() if '说明：' in l or '当前没有待补' in l]);h=z.read('BUSINESS_READER_CN.html').decode();print(re.search(r'文件导出兼容状态：[^<]*',h).group(0))"
rm -rf $D/sN && cp -R $D/snap/fx1-published $D/sN && node $R/scripts/build-workspace.mjs $D/sN/project --full > $D/sN/n.out 2>/dev/null; python3 $D/gen/rcpt.py $D/sN/n.out | grep -E 'archiveStatus|deliveryStatus'
```

- **状态**：CONFIRMED。实际输出：

```
exit=0
ok = True
chain_status = accepted
technicalClosure = accepted
professionalClosure = not_evaluated
archiveStatus = interim
fileExportState = interim_archive
deliveryStatus = partial
['- 当前没有待补的采用作品。', '- 说明：按用户明确要求生成中间导出包；仍有待完成内容，正式归档保持上一版。']
文件导出兼容状态：当前可用内容包（仍有待完成项） · 下一步：无
archiveStatus = not_requested
deliveryStatus = ready
```

### DL-09 复合原稿中的模型稿复制带出章节标题与 `{#id}` 锚点

- **严重度**：P3
- **条款**：PRD §4.2（01:126）「复制直接取得源角色的全文，不含页面标题、标签或后期流程」；PRD §3/F04「可直接复制的原生一体 CN/EN 模型稿」；`references/PROJECT_AUTHORING_START.md:27` 推荐“复合 Markdown 每个独立正文/导演/双语稿使用唯一标题 `{#stable-id}`，引用写 `section_id`”，而去标题的 `content_only` 只在 `FULL_DELIVERY_CONTRACT.md:138` 针对 `target.copy` 说明。
- **位置**：`S/references/file-production.mjs:99-112`（`readRoleOriginal` 默认保留章节标题行，仅 `content_only:true` 时剥离）；`:361`（复制取 `pre.source` 全文）。
- **现象**：V-SOCIAL-01 片级英文稿按文档推荐方式（`section_id`）登记；作品快捷栏“复制整片 · 英文生成稿”得到的文本以 `## 片级英文稿 {#film-prompt-en}` 开头，粘贴进视频模型会带入标题与内部锚点。独立文件登记的静图模型稿复制则与原文件逐字一致（见第 3 节）。
- **复现**：`cd $D/gen && node b1.mjs $D/fx3/project/BUSINESS_READER_CN.html $D/shots 2>&1 | grep 'video quick copy'`（`navigator.clipboard.writeText` 以页面内桩函数截获）
- **状态**：CONFIRMED（headless Chrome）。实际输出：

```
video quick copy EN: "## 片级英文稿 {#film-prompt-en}\n\nVertical 9:16, 10 seconds, two shots: a commuter pulls a matte silver travel mug from a canvas tote, then thumbs the lid open one-handed and sips, with ambient metro arrival sound.\n\n"
```

### DL-10 工作台“依据与交付”没有技术回执

- **严重度**：P3
- **条款**：PRD §4.1（01:120）「依据与交付｜……来源、ZIP、双Excel、实际项目状态及按需展开技术回执」。
- **位置**：`S/references/file-production.mjs:1623-1624`（交付页文件清单与“项目状态”在回执写出前生成，只含 chain_status 等投影）；回执在 `:3415` 才写出。
- **现象**：fx1 工作台中 `DELIVERY_CHAIN_RECEIPT.json`、`technicalClosure`、`professionalClosure` 出现 0 次；交付页文件清单 21 项，不含 ZIP 内的 DELIVERY_CHAIN_RECEIPT.json、FILE_DELIVERY.md、PROJECT_ENTRY.md。
- **复现**：

```bash
for k in DELIVERY_CHAIN_RECEIPT.json technicalClosure professionalClosure FILE_DELIVERY.md; do printf '%s ' $k; grep -o $k $D/snap/fx1-published/project/BUSINESS_READER_CN.html | wc -l; done
grep -o '完整文件清单（[0-9]*）' $D/snap/fx1-published/project/BUSINESS_READER_CN.html
```

- **状态**：CONFIRMED。实际输出：

```
DELIVERY_CHAIN_RECEIPT.json        0
technicalClosure        0
professionalClosure        0
FILE_DELIVERY.md        0
完整文件清单（21）
```

### DL-11 工作台合同 §2 的分组体系与 PRD/代码不一致

- **严重度**：P3（文档与代码/PRD 矛盾）
- **条款**：PRD §4.1（01:122）「一个总览＋五个一级组，不增加兜底组」及组名；同文件 `FULL_DELIVERY_CONTRACT.md:101` 给出的组名（市场与判断、上架与销售、创意与作品、增长与运营、依据与交付）。
- **位置**：`S/references/FULL_DELIVERY_CONTRACT.md:45`（“默认业务分组：研究与决策（overview/…）；经营与上架；作品与导演（…detail…）；经营增长（…economics…）；运营与来源……实际新主题直接填写自己的 `data-domain`、`data-group`”）；代码 `S/references/file-production.mjs:329-338`（`NAV_GROUPS`/`navigationOf`）。
- **现象**：合同 §2 的组名、overview 归属（研究组内）、detail（作品组）、economics/measurement（增长组）及“自定义 data-group”均与产物不符：实际产物为“项目总览”独立 + 市场与判断/上架与销售/创意与作品/增长与运营/依据与交付；detail→上架与销售›实际详情；economics/measurement→依据与交付›完整交付与测算；自定义组不生效（见 DL-04）。
- **复现**：`sed -n 45p $R/references/FULL_DELIVERY_CONTRACT.md; sed -n 101p $R/references/FULL_DELIVERY_CONTRACT.md; cd $D/gen && node b1.mjs $D/fx3/project/BUSINESS_READER_CN.html $D/shots 2>&1 | grep 'DESKTOP nav tree'`
- **状态**：CONFIRMED。实际产物一级组（headless Chrome）：`["市场与判断","上架与销售","创意与作品","增长与运营","依据与交付"]`，另“项目总览”为独立顶层链接。

### DL-12 上架精选副本目录名与文档规则不符

- **严重度**：P3（文档与代码矛盾）
- **条款**：`FULL_DELIVERY_FILE_EXPORT.md:70-71`：副本固定为 `…/images/<顺序_作品ID>.<原扩展名>`，原稿复制到 `prompts/<顺序_作品ID>/`，并要求按 order/work_id 与目录、文件名一一对应核对。
- **位置**：`S/references/file-production.mjs:844`（`placementStem = order + '_' + work_id + '--' + sha256(placementId)[:16]`）。
- **现象**：实际目录为 `prompts/1_W-GAL-01--e9b05eb340137e7a/`；按文档推导的 `prompts/1_W-GAL-01/` 不存在。README/CSV 中的链接正确，问题在文档描述过时，依文档核对会误报缺失。
- **复现**：`find $D/snap/fx2-published/project/LISTING_SELECTED -type d -name 'prompts' -exec ls {} \;`
- **状态**：CONFIRMED。实际输出：`1_W-GAL-01--e9b05eb340137e7a`

### DL-13 Listing 工作簿说明页范围行缺语种

- **严重度**：P3
- **条款**：规格 §6.3（03:239）「按实际范围/语种和平台字段展示」。
- **位置**：`S/references/file-production.mjs:3026`（拼接 `scope.locale`；`scopes.json` 合同只有 `locales` 数组，见 `S/scripts/project-author.py:170-180`）。
- **现象**：LISTING_WORKSPACE 表中 S-MY-SHP 一行不显示 ms-MY（各数据表的 locale 列正常）。
- **复现**：`python3 -I $D/gen/xl.py $D/snap/fx1-published/project/LISTING_上架编辑工作簿.xlsx | grep A6`
- **状态**：CONFIRMED。实际输出：`A6[s:'S-MY-SHP'] B6[s:'Shopee 马来西亚 · 350ml 随行杯（模拟） · SKU-MUG-350 · shopee · MY']`

### DL-14 交付 ZIP 写入本机绝对路径

- **严重度**：P3
- **条款**：规格 §6.5（ZIP 含“恢复所需资料”、可恢复）；`S/references/file-production.mjs:3374` 注释称其为 “portable receipt”；`references/20-work-production-batches.md:60`「不将外部私有路径当成可移植交付」。
- **位置**：`S/scripts/verify_delivery_chain.py:1248`（`"project_root": str(root)`，经 `file-production.mjs:3414` 原样写入 ZIP 内回执）；`S/references/file-production.mjs:3455`（FILE_DELIVERY.md 写入归档绝对路径）。
- **现象**：解包正式 ZIP 到新目录重建，53 项中仅 DELIVERY_CHAIN_RECEIPT.json 与 FILE_DELIVERY.md 不同，差异全部是本机绝对路径（暴露操作者用户名与目录结构，且随解包位置变化）。
- **复现**：

```bash
rm -rf $D/sX && mkdir -p $D/sX/proj $D/sX/out && python3 -I ~/.local/.sys/.v2/ws/cbcc/.scripts/unz.py $D/fx3/out/FULL.zip $D/sX/proj
node $R/scripts/build-workspace.mjs $D/sX/proj --full --archive $D/sX/out/FULL.zip --close >/dev/null 2>&1; echo "exit=$?"
python3 -I -c "
import zipfile,difflib
a=zipfile.ZipFile('$D/fx3/out/FULL.zip');b=zipfile.ZipFile('$D/sX/out/FULL.zip')
print('differing entries:',[n for n in sorted(set(a.namelist())&set(b.namelist())) if a.read(n)!=b.read(n)])
for n in ['DELIVERY_CHAIN_RECEIPT.json','FILE_DELIVERY.md']:
    print('\n'.join(l[:160] for l in difflib.unified_diff(a.read(n).decode().splitlines(),b.read(n).decode().splitlines(),lineterm='',n=0) if l[:1] in '+-' and not l.startswith(('+++','---'))))"
```

- **状态**：CONFIRMED。实际输出：

```
exit=0
differing entries: ['DELIVERY_CHAIN_RECEIPT.json', 'FILE_DELIVERY.md']
-  "project_root": "/Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/fx3/project",
+  "project_root": "/Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/sX/proj",
-- 本次：正式交付包已生成 · /Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/fx3/out/FULL.zip
+- 本次：正式交付包已生成 · /Users/cc/.local/.sys/.v2/ws/cbcc/.work/deliv/sX/out/FULL.zip
```

fx3 前置（DL-06/07/09/11/14 使用）：

```bash
cd $D && rm -rf fx3 && cp -R snap/fx2-published fx3 && rm -rf fx3/out && mkdir fx3/out
python3 -B - <<'EOF'
import json
from pathlib import Path
Path('fx3/project/RESEARCH/NASTY.md').write_bytes(('\n# 特殊字符原稿 {#nasty}\r\n\r\n第一行 & < > " \' 原样\r\n</code></pre><script>alert(1)</script>\r\n\tTab 开头行\r\n```\r\n# 围栏内伪标题\r\n```\r\nCRLF 结尾\r\n').encode('utf-8'))
Path('fx3/in/batch2.json').write_text(json.dumps({"records":[{"work_id":"B-NASTY","record_kind":"business","title":"特殊字符 \"引号\" <标题>","professional":"market","authoring_revision":"1","production_decision":"adopted","scope_ids":["S-MY-SHP"],"target_locales":["ms-MY"],"original_paths":[{"role":"market","path":"RESEARCH/NASTY.md"}],"presentation":{"domain":"market"}}]},ensure_ascii=False),encoding='utf-8')
EOF
node $R/scripts/build-workspace.mjs $D/fx3/project --register $D/fx3/in/batch2.json >/dev/null
node $R/scripts/build-workspace.mjs $D/fx3/project --full --archive $D/fx3/out/FULL.zip --close > $D/fx3/run1.out 2> $D/fx3/run1.err; echo "exit=$?"   # 实测 exit=0, accepted, published
```

---

## 3. 已核对且一致

- **母版三源一致**：`assembleFramework()` 输出、`references/CBCC_WORKSPACE_NATIVE.html`、`assets/workspace/01–18.md` 按 SOURCE.json 剥离组装三者逐字节相同（129637 字节，sha256 `4214568d…5c780b`），各分片 bytes/sha256/offset 均符合（`node gen/frame.mjs $R`）。
- **端到端**：fx1–fx4 用自带 init/register/`--full --archive --close` 均得到正式 ZIP；CLI 与 ZIP 内回执的 `technicalClosure` 在 published、`.revision.zip`、`.interim.zip`、归档失败四种情形下一致；`professionalClosure` 恒为 `not_evaluated`。
- **归档失败不报技术成功**：`.tar` 目标、父路径为文件、目标目录不可写（chmod 555）、路径含符号链接四种失败均为 `archiveStatus=failed`、`technicalClosure=pending`、退出 1；PROJECT_ENTRY、HTML 项目状态改写为 `no_archive`。（仅 `ok` 字段问题见 DL-02。）
- **旧归档保全**：已有同名 ZIP 时另写 `FULL.revision.zip`，原 ZIP 逐字节不变；项目内相对归档路径两次构建，新包不含旧包或自身。
- **项目锁与退出码**：并发第二个构建 `exit=2`「active project operation; retry serially」；死 PID 的 `.build.lock` 被回收；内容不可解析的锁拒绝（exit 2）；作者未完成登记拒绝构建（exit 2）。
- **经营测算工作簿**：公式均为同行左侧引用 + `IF(COUNT(..)=n, IFERROR(expr,""), "")`；43 示例缓存值正确；未知税费、未知成本、曝光未知 → 空白；曝光 0 → 空白；空值链式传播（毛利引用空贡献 → 空）；0 保留为数值；`calcPr fullCalcOnLoad=1`；工作表名唯一。`operatingFormula` 实测：右侧列、`SUM()`、`^`、`A1` 形式、`.5`、`1e3`、>2048 字符、>256 词法单元均拒绝（`node gen/formula.mjs …`），与附录C一致。
- **Listing 编辑工作簿**：全部为文本单元格，`=00123` 未被当公式；未知值为空；建议值与正式字段分表；存在精选时含 LISTING_SELECTION 表。
- **HTML 结构**：项目总览 + 五个一级组，无第六个兜底组；作品不进入一级导航；静态目录（无 JS）链接 21/21 个页面与作品；无 JS 时静态目录可见、全部 `details.page` 可展开、首页展开。33/33 个原稿块经 HTML 解码后与 `readRoleOriginal` 结果逐字一致（含 CRLF→`&#13;`、`&<>`、`</code></pre><script>` 转义，无脚本注入）；内嵌 JSON 将 `<` 转义为 `<`。
- **浏览器（headless Chrome，本机断网）**：桌面与移动（390×844、触控）导航树相同；移动目录抽屉打开、无横向溢出；深链直达作品；作品目录筛选后进入作品再“返回目录”保留筛选词与结果数；布局切换写入 URL 且内部链接同步 `view=`；静图 CN/EN 复制与原文件逐字一致。
- **统计**：PRD §4.3 假例（15 图形 + 3 影片 + 1 详情）结果为作品 19、图形导演/中/英各 15（合 45）；精选按 `(scope_id,locale,surface,slot,seat,order,work_id)` 去重；未生成媒体不计实际媒体；总览、作品目录与 CLI `statistics` 使用同一函数。
- **ZIP**：所有条目与项目文件逐字节相同、CRC 通过、非 ASCII 名均带 UTF-8 标记、全部登记原稿在包内、无自包含；从解包目录重建得到 accepted 正式包（差异仅 DL-14 所述路径）。

## 4. 未运行 / 限制

- **Excel 实际重算**：NOT_RUN——本机无可脚本化的表格引擎（WPS 为 GUI 应用，未驱动）；仅做公式结构、单元格与缓存值核对。
- **compare_listing_workbook.py 的 openpyxl 路径**：NOT_RUN——无 openpyxl 且不允许安装；比较逻辑以替换读取函数的 harness 执行（DL-05）。
- **系统剪贴板**：未用真实剪贴板，复制以页面内 `navigator.clipboard.writeText` 桩函数截获传入文本。
- **历史深链回归、`--embed` 媒体内嵌、连续详情屏端到端**：NOT_RUN——无历史夹具与真实媒体；详情统计仅以 `summarizeWorkspace` 单元计算覆盖。
- 未重复已确立事项（RELEASE_INVENTORY 152/152、`--runtime-check`、`test_delivery_semantics.py`、`test_open_collection.py`）。
