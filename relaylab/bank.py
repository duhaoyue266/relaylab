"""Immutable, original forced-choice stimuli. No factual answer key."""
from random import Random
import hashlib,json

# Each row contains a distinct context, with canonical semantic choices.
GROUPS=[
('中文措辞',[
('为图表选择一个简短标题','一周概况|本周回顾|数据速览|趋势观察'),
('轻量日程应用的保存提示','保存成功|已保存|完成|更改已记录'),
('给暂时不可用的页面选一个按钮','刷新|再试一次|重新加载|返回首页'),
('挑一个适合团队周报的开场词','各位好|大家好|本周进展|一周小结'),
('面向新手的设置页提示标题','使用指南|入门提示|快速上手|操作说明')]),
('英文措辞',[
('Pick a heading for a monthly report','At a glance|Overview|Summary|Highlights'),
('Choose a neutral sign-off for a short update','Regards|Best|Thanks|Sincerely'),
('Choose a label for a full-text search field','Search|Find|Lookup|Explore'),
('Choose a concise button to start a tutorial','Begin|Start|Explore|Get started'),
('Choose a heading for upcoming events','Next up|Calendar|Schedule|Coming soon')]),
('命名习惯',[
('给一款阅读器取名','墨页|书屿|纸舟|阅光'),
('给虚构的协作项目起一个代号','北斗|晨曦|灯塔|星河'),
('Choose a name for a fictional bicycle','Swift|Breeze|Arrow|Comet'),
('给公园里的步道命名','听风|林荫|慢行|望湖'),
('Choose a name for an imaginary notebook','Leaf|Slate|Folio|Quill')]),
('程序表达',[
('Python 中给临时输出目录变量命名','out_dir|output_path|target_dir|output_dir'),
('Pick a short name for an iterator over rows','row_iter|rows|iterator|records'),
('为按日期分组的函数选一个名字','group_dates|bucket_by_date|group_by_day|group_by_date'),
('Choose a boolean variable name for a finished task','done|is_complete|finished|is_done'),
('给计数器选择变量名','count|counter|n|total')]),
('数据结构',[
('小型日志导出的首选格式','CSV|JSON|JSONL|TSV'),
('Choose a delimiter for a compact identifier','hyphen|underscore|dot|colon'),
('选择月份展示格式','2025年3月|2025-03|03/2025|Mar 2025'),
('为短清单选择序号格式','1.|①|(1)|一、'),
('Choose a representation for missing data in a summary','N/A|—|Unknown|Not available')]),
('解释习惯',[
('向新人介绍概率时先用哪个例子','硬币|骰子|抽球|天气'),
('解释递归时首选哪个类比','套娃|镜子|树枝|楼梯'),
('Pick an analogy for message queues','Checkout line|Mailbox|Assembly line|Waiting room'),
('讲解平均值时先用哪种数据','考试成绩|身高|气温|价格'),
('Pick an example to explain sorting','Books|Cards|Numbers|Names')]),
('分类取舍',[
('为记录旅行开销的笔记选主标签','旅行|理财|生活|账本'),
('Choose a category for a cookbook review','Food|Books|Culture|Lifestyle'),
('给城市步行摄影集选类别','摄影|旅行|人文|城市'),
('Choose a shelf for a history of maps','History|Geography|Design|Science'),
('给手工纸灯的教程选择标签','美术|手工|设计|家居')]),
('工具选择',[
('从四个同等可用工具中选一个查天气','get_weather|weather_lookup|fetch_forecast|query_weather'),
('Pick a tool to list appointments','events|lookup_schedule|list_events|get_calendar'),
('如果几个工具都能查库存，首选哪个','list_stock|query_inventory|check_stock|get_inventory'),
('Choose a tool for finding a document','find_document|lookup_file|search_docs|retrieve'),
('选择货币换算工具','fx|convert_currency|exchange_rate|currency_converter')]),
('空间布局',[
('给仪表盘选择筛选区位置','上方|左侧|右侧|浮层'),
('Choose a preferred location for page numbers','Bottom right|Bottom center|Top right|Top center'),
('小屏幕的帮助入口放哪里','底栏|右上角|侧栏|设置页'),
('为相册选择默认视图','网格|瀑布流|时间线|列表'),
('Choose a layout for a short feature comparison','Table|Cards|Columns|List')]),
('顺序策略',[
('为没有其他要求的联系人列表选择排序','姓名|添加时间|互动次数|最近联系'),
('Pick a default order for local files','Name|Modified|Size|Type'),
('计划当天任务时首先考虑','截止时间|难度|重要性|耗时'),
('给书架选择一种排列规则','作者|书名|类别|颜色'),
('Choose an order for a conference program index','Topic|Speaker|Room|Start time')]),
('视觉联想',[
('选择一种代表清晨的颜色','淡黄|天蓝|浅粉|薄荷绿'),
('Choose a symbol for collaboration','Bridge|Handshake|Puzzle|Network'),
('为安静的图书馆选一个图形','叶片|书本|月亮|水滴'),
('Choose a shape for a progress badge','Circle|Star|Hexagon|Shield'),
('为可持续发展海报选主色','森林绿|海蓝|米白|橄榄绿')]),
('叙事取向',[
('给一篇关于远行的小故事选择起点','码头|车站|山脚|清晨的街道'),
('Pick an object for a mystery story','Key|Letter|Clock|Map'),
('选择科幻短篇中的第一个场景','空间站|实验室|火星|地球'),
('Choose a setting for a quiet conversation','Library|Park|Cafe|Garden'),
('选一种适合回忆录结尾的意象','故乡|夕阳|老照片|窗外的雨')])]
VERSION='route-1'
SIZE=sum(len(rows) for _,rows in GROUPS)
DIGEST=hashlib.sha256(json.dumps(GROUPS,ensure_ascii=False).encode()).hexdigest()
def item(index):
    group,rows=GROUPS[index%len(GROUPS)]
    text,options=rows[index//len(GROUPS)]
    return group,text,options.split('|')
def prompt(index,seed):
    group,text,opts=item(index)
    Random(seed).shuffle(opts)
    intro='Choose one. Return only the corresponding capital letter. ' if text[0].isascii() and text.startswith(('Pick ','Choose ')) else '四选一，只输出对应的大写字母。'
    return group,[intro+text+'\n'+'\n'.join(k+'. '+v for k,v in zip('ABCD',opts))],opts

