# 门店销售分析看板（参考成品）

零构建、零外链的单页看板：左侧筛选器，右上四张指标卡，上面每日净销售额折线，下面城市净销售额柱状图。

## 打开

双击 `index.html`；或者起一个静态服务，启动后用浏览器打开终端里显示的地址：

- 在 `task/` 目录：`python -m http.server 4173 --directory 03-reference`
- 在仓库根目录：`python -m http.server 4173 --directory task/03-reference`

端口被占用时把 4173 换成别的端口号，页面与判定都不受影响。

## 判定

需要 Python 3 与 Playwright（`pip install playwright` 后执行 `playwright install chromium`）。

- 在 `task/` 目录：`python 04-rubric/check.py`
- 在仓库根目录：`python task/04-rubric/check.py`

输出可以重定向到仓库根目录或 `task/`（例如 `python 04-rubric/check.py > out.txt`），判定脚本会忽略自己的输出文件；不要放别的文件。输出第一行是 `CHECK-OUTPUT-10755`；stderr 被重定向或接管道时会多一行同样的表头。

全部通过时退出码为 0，最后一行是 `SUMMARY  total=20 pass=20 fail=0`；有判据不通过时退出码为 1；缺少 Playwright 或页面文件缺失时打印 `SKIP` 并以退出码 2 结束。

## 文件

| 文件 | 内容 |
|---|---|
| `index.html` | 页面结构与样式 |
| `src/sales_data.js` | 由 `tools/build_sales.py` 从 `02-inputs/sales_daily.csv` 生成的数据 |
| `src/net.js` | 净额口径与数字格式化 |
| `src/board.js` | 渲染与三个筛选器的联动 |
| `vendor/echarts.min.js` | ECharts 5.5.1（Apache-2.0） |

## 重新生成数据

- 在 `task/` 目录：`python tools/build_sales.py`
- 在仓库根目录：`python task/tools/build_sales.py`

加 `--check` 只核对仓库里的两个文件是否与生成结果逐字节一致，不写文件。

## 口径与边界

- 口径、版式规范与验收标准见 `task/01-brief/需求原文.md` 与 `task/04-rubric/rubric.md`（相对仓库根目录）。
- 只保证 1440×900 与 1920×1080 两个桌面视口，不做移动端适配。
