"""Rich template content library, optimizer, live HTML preview & one-click creation."""
from __future__ import annotations
import copy
import re

from sqlalchemy.orm import Session

from backend.database.session import session_scope
from backend.models.tables import Article, ContentTemplate
from backend.providers import llm_provider as llm
from backend.services.image_generation import templates as img_tpl
from backend.services.writing import writer

WRITING_TEMPLATE_DEFAULTS: dict[str, dict] = {
    "news_flash": {
        "category": "AI资讯",
        "recommended_visual": "memo_note",
        "word_range": "350-500 字",
        "title_formulas": [
            "{对象}刚发了新功能：以后{动作}省事很多",
            "刚试了{对象}的新变化，这2点最实用",
            "{对象}更新了！普通人最该关注这一条",
            "别只看热闹：{对象}这次改动真正影响谁",
        ],
        "structure_steps": [
            {"label": "1. 一句话直给发生了什么", "guide": "不绕弯子，3秒说清谁发布了什么，解决什么日常麻烦。"},
            {"label": "2. 最核心的 2-3 个真实变化", "guide": "只挑能感知到的变化和真实数字，不抄官方通稿形容词。"},
            {"label": "3. 对普通人/开发者的影响", "guide": "说明谁用得上、省了什么时间或钱、有什么局限。"},
            {"label": "4. 我的随口判断 + 互动", "guide": "给一句冷静看法，问读者会不会去试。"},
        ],
        "prompt_rules": (
            "用第一人称聊天口吻写 AI 快讯，像刚刷到消息顺手分享给朋友。"
            "禁止用「震惊/颠覆/底层逻辑/闭环/一文看懂/干货满满」，不堆感叹号，整篇最多 1 个表情，总长 350-500 字。"
        ),
        "skeleton_body": (
            "刚看到{主题/产品}放出了新动作，简单翻了一遍更新说明，挑几个最实在的点记一下。\n\n"
            "先说重点：这次主要是把{核心变化}做顺了，原本需要{旧做法耗时/步骤}的事情，现在{新做法结果}。\n\n"
            "具体有两处比较明显：\n"
            "1. {亮点一：写了什么具体能力或数据}\n"
            "2. {亮点二：使用门槛或费用有什么变化}\n\n"
            "不过也别急着吹，实际用下来要注意{局限性/适用前提}。如果你平时经常需要{适用场景}，倒是可以先去试一圈。\n\n"
            "你们平时遇到类似需求一般用什么工具解决？评论区聊聊。"
        ),
        "example_title": "Cursor刚更新的规则功能，省了我半小时",
        "example_body": (
            "刚把 Cursor 更新到新版，顺手试了一下目录级的规则配置，确实比以前每次在聊天框里重复交代省事。\n\n"
            "以前写代码前总得贴一大段规范，现在直接把常用约定存进项目文件夹，AI 自己就会先读一遍再动手。\n\n"
            "有两点最明显：一是团队里大家写出来的代码风格终于统一了；二是改老项目时不容易顺手改坏旁边的逻辑。不过前提是自己得先把规范写清楚，不然规则文件写得含糊，AI 一样会跑偏。\n\n"
            "你现在写代码是每次临时敲提示词，还是已经开始整理固定规则了？"
        ),
        "default_hashtags": ["AI工具", "效率提升", "AI日常", "科技资讯", "实用工具"],
        "is_builtin": True,
    },
    "tech_deep_dive": {
        "category": "技术解读",
        "recommended_visual": "editorial_paper",
        "word_range": "500-750 字",
        "title_formulas": [
            "用大白话讲清楚：{技术名称}到底怎么工作的",
            "为什么{技术/方案}比老办法好用这么多",
            "拆完{项目/论文}，我记住了这3个关键设计",
            "别被术语吓到，{技术名称}其实就干了一件事",
        ],
        "structure_steps": [
            {"label": "1. 生活化类比引子", "guide": "用一个日常例子点明这项技术解决什么卡点。"},
            {"label": "2. 原来怎么做 vs 现在怎么做", "guide": "用对比讲清楚它和旧方案的本质差别。"},
            {"label": "3. 关键原理拆解（不超过3点）", "guide": "少用生造词，每一点配合一句具体例子。"},
            {"label": "4. 局限与真实成本", "guide": "客观写出它在什么情况下会失效或变贵。"},
        ],
        "prompt_rules": (
            "用懂技术但说话接地气的工程师口吻写技术拆解。"
            "必须有新旧方案对比和真实局限性提醒，禁用「降维打击/赋能/底层逻辑/闭环/赛道」，总长 500-750 字。"
        ),
        "skeleton_body": (
            "最近很多人都在聊{技术/方案名称}，刚看文档容易被一堆名词绕晕，其实把它拆开看，核心就干了一件事：{一句话原理}。\n\n"
            "以前我们做{应用场景}时，常见做法是{旧方案做法}，最大的麻烦在于{旧方案缺点}。\n\n"
            "而这次的新思路换了个方向：\n"
            "1. {关键机制一：用白话解释怎么运作}\n"
            "2. {关键机制二：为什么这样更快/更稳}\n\n"
            "当然它也不是万能的，目前在{局限/边界条件}下还是会翻车，而且{成本或前置条件}。\n\n"
            "如果是做{适用人群/项目}，很值得花半小时搭个小例子试一下；如果只是日常简单需求，老方案其实也够用。"
        ),
        "example_title": "用大白话讲清：AI记忆库到底怎么工作的",
        "example_body": (
            "最近很多人在聊给 AI 加长期记忆，其实原理没有那么玄，就像给刚入职的同事配了一本随时可翻的工作备忘录。\n\n"
            "以前每次新开对话，AI 都像失忆一样得重新交代背景；如果硬把全部历史记录塞进提示词，不仅费钱，回答还会变慢、抓不住重点。\n\n"
            "现在的做法是拆成两步：先把聊过的关键偏好提炼成几行短笔记存下来，下次提问时只把和当前话题相关的那几行找出来塞给它。\n\n"
            "不过实测下来，如果前期提取的笔记太乱，反而会把 AI 带偏，所以定期删掉过期信息比无脑堆记录更重要。"
        ),
        "default_hashtags": ["技术分享", "AI原理", "程序员日常", "人工智能", "开发笔记"],
        "is_builtin": True,
    },
    "tool_tutorial": {
        "category": "AI教程",
        "recommended_visual": "memo_note",
        "word_range": "450-650 字",
        "title_formulas": [
            "手把手试了一遍：用{工具}半小时搞定{任务}",
            "把{繁琐工作}交给{工具}，这3步就能跑通",
            "亲测好用的{场景}流程，照着做就行",
            "做{任务}总返工？换这个3步法省一半时间",
        ],
        "structure_steps": [
            {"label": "1. 场景与真实耗时对比", "guide": "说明以前人工要多久，用这个流程能省多少事。"},
            {"label": "2. 准备工作（工具/材料）", "guide": "列清楚需要准备什么，不要藏着掖着。"},
            {"label": "3. 3 步实操流程", "guide": "用 1. 2. 3. 写清每一步怎么点、怎么输入，最好附关键提示词。"},
            {"label": "4. 容易踩的坑", "guide": "提醒 1-2 个新手最容易出错的地方。"},
        ],
        "prompt_rules": (
            "写一份普通人周末看一眼就能跟着做的 AI 实操教程。"
            "步骤清晰到可以直接照抄，禁用「保姆级/全网最全/SOP/痛点/赋能/闭环」，总长 450-650 字。"
        ),
        "skeleton_body": (
            "前几天帮朋友处理{具体任务}，原本手工弄起码要花{原耗时}，试着用{工具名称}跑了一遍，大概{新耗时}就交差了，顺手把步骤记下来。\n\n"
            "先准备两样东西：{准备工作一}、{准备工作二}。\n\n"
            "具体分 3 步：\n"
            "1. {第一步：把原始材料整理成什么样丢给工具}\n"
            "2. {第二步：怎么写要求，重点交代结果格式和限制}\n"
            "3. {第三步：拿到结果后人工重点核对哪几处}\n\n"
            "实测有两个小坑要避开：一是{避坑点一}；二是{避坑点二}。\n\n"
            "如果你平时也要经常整理{类似场景}，照着这 3 步先跑一遍小例子，顺手了再慢慢改细节。"
        ),
        "example_title": "用AI整理每周会议纪要，3步省下半小时",
        "example_body": (
            "以前每次开完一小时会，光听录音整理待办就得折腾半小时。这周试了固定三步法，基本十分钟就能发群里。\n\n"
            "准备工作很简单：会议录音转成纯文字稿，再准备一份自己常用的纪要格式。\n\n"
            "1. 先把逐字稿丢进去，让它只做一件事：删掉口水话，按议题分段。\n"
            "2. 接着再补一句要求：只列「谁在什么时间前完成什么事」，没明确负责人的单独标出来。\n"
            "3. 最后自己花两分钟核对人名、数字和截止日期。\n\n"
            "踩过一次坑：别指望一次丢进去就直接完美出稿，拆成两轮对话效果稳很多。"
        ),
        "default_hashtags": ["AI教程", "办公效率", "AI实用技巧", "打工人效率", "工具分享"],
        "is_builtin": True,
    },
    "github_recommend": {
        "category": "开源项目",
        "recommended_visual": "github_project",
        "word_range": "400-600 字",
        "title_formulas": [
            "GitHub 翻到一个宝藏开源项目：{项目名}",
            "免费开源！这个叫{项目名}的工具真能省事",
            "刚在趋势榜看到{项目名}，适合这几类人",
            "终于不用买收费软件了：{项目名}本地就能跑",
        ],
        "structure_steps": [
            {"label": "1. 一句话说清这项目干嘛的", "guide": "不要直接贴英文 README，用中文说人话。"},
            {"label": "2. 解决了什么老麻烦", "guide": "对比收费工具或传统做法的痛处。"},
            {"label": "3. 值得留意的 3 个亮点", "guide": "挑真正实用、影响体验的特性。"},
            {"label": "4. 上手门槛与适合谁", "guide": "诚实说明需不需要显卡/命令行/科学环境。"},
        ],
        "prompt_rules": (
            "像给同事安利好用开源工具一样写 GitHub 推荐。"
            "必须如实说明上手门槛和适用人群，不吹嘘 Star 数，禁用「史上最强/秒杀/闭环/降维打击」，总长 400-600 字。"
        ),
        "skeleton_body": (
            "昨天翻 GitHub 的时候发现一个叫 {项目名} 的开源项目，简单说就是帮你{一句话核心用途}的。\n\n"
            "以前做这件事要么买很贵的订阅工具，要么自己写一堆零散脚本，用起来挺别扭。\n\n"
            "拉下来试了试，有几个地方挺实用：\n"
            "1. {亮点一：比如本地运行/隐私安全/支持什么格式}\n"
            "2. {亮点二：配置简单/界面直观}\n"
            "3. {亮点三：开源协议友好/方便二次修改}\n\n"
            "门槛也要说清楚：目前主要适合{适用人群}，部署需要{环境要求，如 Python/Docker}，完全没接触过命令行的朋友上手会有点吃力。\n\n"
            "平时有{对应需求}的可以先去仓库看看文档。"
        ),
        "example_title": "GitHub翻到个免费开源工具，本地管密钥省心",
        "example_body": (
            "做项目多起来之后，各种 API Key 和环境变量散落在不同电脑里特别头疼。最近翻到 Infisical 这个开源项目，试着在测试机上跑了一下。\n\n"
            "它做的事很直接：把项目里的密钥集中管起来，支持本地开发拉取，也方便团队同步，不用再微信里传来传去。\n\n"
            "亮点主要是三块：界面干净、命令行接进去只改一行启动命令、开源协议支持自己私有部署。\n\n"
            "不过个人小项目如果只有一两个环境变量，直接用本地 .env 文件更轻便；等项目超过三个或者要和别人协作时再上它会顺手很多。"
        ),
        "default_hashtags": ["GitHub", "开源项目", "开发者工具", "效率工具", "编程日常"],
        "is_builtin": True,
    },
    "beginner_guide": {
        "category": "AI教程",
        "recommended_visual": "memo_note",
        "word_range": "400-600 字",
        "title_formulas": [
            "零基础也能看懂：{概念}到底是干嘛的",
            "刚接触AI？先把{主题}这3件事弄明白",
            "别被教程吓到了，用好{工具/概念}其实很简单",
            "普通人用{主题}，最容易忽略的3个小细节",
        ],
        "structure_steps": [
            {"label": "1. 日常生活类比开头", "guide": "用点菜、带实习生、记账等常见场景切入。"},
            {"label": "2. 拆开解释这是什么", "guide": "全程少用英文缩写，遇到术语顺手翻译。"},
            {"label": "3. 普通人能拿它做什么", "guide": "给 2-3 个下班后就能立刻用上的小场景。"},
            {"label": "4. 一句鼓励 + 小结", "guide": "降低心理压力，鼓励先试一个小动作。"},
        ],
        "prompt_rules": (
            "写给零基础普通人的 AI 科普笔记。温和耐心、不装高深、少用英文术语，"
            "禁用「赛道/赋能/底层逻辑/认知差/红利期/99%的人都不知道」，总长 400-600 字。"
        ),
        "skeleton_body": (
            "最近经常被身边朋友问：{主题/概念}听起来挺玄乎，普通人到底能不能用得上？\n\n"
            "其实不用把它想得太复杂，你可以把它理解成{生活中的类比}。\n\n"
            "平时日常里，最容易用起来的几个小场景是：\n"
            "1. {生活/工作场景一：具体能帮你省什么事}\n"
            "2. {生活/工作场景二：怎么用一两句话让它帮上忙}\n\n"
            "刚开始试的时候不用去背那些长长的模板，只要把「你想要什么结果、给谁看的、不要写什么」这三句话交代清楚，效果就已经比干巴巴问一句好很多。\n\n"
            "你平时最想让 AI 帮你分担哪一件小事？"
        ),
        "example_title": "别再背提示词模板了！像带实习生一样用AI",
        "example_body": (
            "后台常有人问我有没有万能提示词模板，说实话，我自己的收藏夹里存了一堆，后来基本都没用上。\n\n"
            "现在的模型已经挺聪明了，把长长的固定模板硬套上去，反而容易让它写出一股机器味。\n\n"
            "更好用的办法其实就像跟新来的实习生交代工作，说清三件事就够了：这是什么背景、我要拿去给谁看、千万别写成什么样。\n\n"
            "比如别只说「帮我改周报」，换成「这是给老板在手机上看的，帮我把重点缩成三条，别用空洞的套话」，出来的效果会自然很多。"
        ),
        "default_hashtags": ["AI入门", "普通人用AI", "提示词技巧", "AI科普", "日常效率"],
        "is_builtin": True,
    },
    "trend_analysis": {
        "category": "行业趋势",
        "recommended_visual": "editorial_paper",
        "word_range": "500-750 字",
        "title_formulas": [
            "观察了这几周的{领域}，发现玩法悄悄变了",
            "为什么现在越来越多人在做{方向}？",
            "复盘了几个{领域}案例，这3个信号挺明显",
            "从{旧做法}到{新变化}，接下来该怎么选",
        ],
        "structure_steps": [
            {"label": "1. 观察到的具体信号", "guide": "用真实案例或数据引出变化，不空喊大趋势。"},
            {"label": "2. 为什么会这样变", "guide": "分析技术门槛、用户习惯或成本变化带来的推动。"},
            {"label": "3. 短期与长期的影响", "guide": "说清对个人开发者或普通创作者意味着什么。"},
            {"label": "4. 我的判断与一条建议", "guide": "给出克制、有立场、可验证的行动建议。"},
        ],
        "prompt_rules": (
            "以冷静复盘手记口吻写趋势观察。必须结合具体案例或事实，避免宏大叙事和制造焦虑，"
            "禁用「破局/红利期/矩阵/底层逻辑/闭环/赛道/天花板」，总长 500-750 字。"
        ),
        "skeleton_body": (
            "这几天集中翻了一批关于{主题/领域}的真实分享，对比半年前的讨论，能明显感觉到大家的做法在变。\n\n"
            "以前大家聊得最多的是{旧阶段玩法}，但最近跑出来的不少例子，都在做同一件事：{观察到的新变化}。\n\n"
            "背后其实很现实：\n"
            "一方面，工具本身的门槛降下来了，{驱动因素一}；\n"
            "另一方面，用户越来越不买纯概念的账，大家更愿意为{驱动因素二}买单。\n\n"
            "对我自己来说，最直接的启发是别急着去做大而全的东西。先挑一个身边人真正在吐槽的小麻烦，花几天做个最小可用版本拿出去试水，往往比空想方向靠谱得多。"
        ),
        "example_title": "看了十几个AI小产品案例，玩法确实变了",
        "example_body": (
            "这周抽空整理了十几个最近热度很高的 AI 小产品分享，发现一个挺有意思的变化：大家越来越少讲宏大愿景，反而都在抠极细的小需求。\n\n"
            "半年前很多人还想着做一个大而全的聊天平台，现在跑出来的案例，往往只解决一件事——比如帮小商家批量出图、把个人做 PPT 的经验打包成可复用指令。\n\n"
            "原因也不难猜，基础模型越来越便宜，拼功能数量已经没优势了，谁更懂某个小圈子里的真实麻烦，谁就更容易拿到第一批真实用户。\n\n"
            "如果你也在琢磨用 AI 做点副业或小工具，不妨先从自己熟悉的行业小痛点下手。"
        ),
        "default_hashtags": ["AI观察", "独立开发", "AI产品", "经验复盘", "AI商业"],
        "is_builtin": True,
    },
}


VISUAL_TEMPLATE_DEFAULTS: dict[str, dict] = {
    "memo_note": {
        "theme_key": "memo_note",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 6,
        "slide_roles": [
            "P1 封面：手记标题 + 荧光重点标记 + 真实引子 + 左滑提示",
            "P2 共性拆解：为什么这类内容容易被点赞收藏",
            "P3 案例对比：去掉水话，浓缩方向、做法与客观收益",
            "P4 经验提纯：最值得记住的 3-4 条实操认知",
            "P5 实操步骤：周末就能动手的 3 步 + 避坑提醒",
            "P6 结尾复盘：核心小结 + 评论区互动提问",
        ],
        "typography_notes": "暖纸底色 + 荧光黄重点底纹 + 无阴影细分割线，最贴近小红书真人手机备忘录笔记，AI 识图风险最低。",
        "image_prompt_template": "Minimalist sunlit study desk flatlay, open cream dotted notebook, pastel yellow highlighter, minimalist desk lamp, soft linen desk mat, calm morning daylight, authentic Japanese magazine photography aesthetic, realistic candid photography, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "笔记复盘", "title": "翻了3篇高赞AI笔记，普通人可以这样试", "subtitle": "不堆复杂概念，只留能直接上手的经验", "swipe_hint": "往左滑看笔记 →"},
        "sample_inner": {"title": "普通人可以先试的 3 步", "points": ["挑一个真实小问题｜去评论区看大家反复问什么", "两天做出最小版本｜先整理成模板或小工具", "写实操过程复盘｜比硬推产品更容易拿自然流量"], "callout": "避坑：别一上来花几周憋大系统，先找两三个人试用"},
        "is_builtin": True,
    },
    "editorial_paper": {
        "theme_key": "editorial_paper",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 6,
        "slide_roles": [
            "P1 杂志封面：衬线大标题 + 克制副标题 + 大留白",
            "P2 背景切入：观察到的真实变化",
            "P3 案例或数据：左细线卡片清晰列出重点",
            "P4 深度经验：关键方法拆解",
            "P5 行动建议：可执行步骤 + 提醒",
            "P6 写在最后：总结与互动",
        ],
        "typography_notes": "米白纸张底色 + 衬线标题 + 1px 杂志细框线，适合深度解读、行业观察与书单/方法论笔记。",
        "image_prompt_template": "Warm sunlit corner cafe table photography, open linen-bound journal, fountain pen, matte stoneware latte cup, gentle afternoon window light and plant leaf shadows, candid lifestyle shot on 35mm lens, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "深度手记", "title": "看了十几个AI小产品，玩法悄悄变了", "subtitle": "从大而全平台转向极细的真实需求", "swipe_hint": "往左滑看笔记 →"},
        "sample_inner": {"title": "提炼出的 3 条观察", "points": ["切入具体小麻烦｜比空泛通用工具更容易留人", "把个人经验打包｜标准化交付才更有复售空间", "先验证再扩功能｜拿到真实反馈后再投入开发"], "callout": "建议：从自己最熟悉的行业小需求下手"},
        "is_builtin": True,
    },
    "case_breakdown": {
        "theme_key": "case_breakdown",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 6,
        "slide_roles": [
            "P1 封面：案例合集标题 + 真实样本数据背书",
            "P2 为什么被收藏：拆解高赞高藏背后的原因",
            "P3 案例精华：横向对比各案例做法与变现",
            "P4 关键经验：提纯可复用认知",
            "P5 具体怎么试：3 步动手清单 + 避坑",
            "P6 复盘互动：总结与提问",
        ],
        "typography_notes": "暖纸底色搭配玫红/琥珀双色左细线卡片，适合多案例横向对比拆解。",
        "image_prompt_template": "Minimalist warm sunlit home workspace desk by a window, ceramic cup, folded paper notes, subtle plant shadow on matte cream wall, candid everyday photography, 35mm film texture, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "案例拆解", "title": "3个跑通变现的AI小项目对比", "subtitle": "去掉滤镜，只看真实做法、变现与门槛", "swipe_hint": "往左滑看拆解 →"},
        "sample_inner": {"title": "3 个案例核心路径", "points": ["本土化小工具｜抄成熟需求做本地差异化", "模板数字产品｜把专业经验写成可复用指令", "小商家外包交付｜用 AI 把半天活压成半小时"], "callout": "注：收益数据均为作者自述，实操请先小成本验证"},
        "is_builtin": True,
    },
    "news_flash": {
        "theme_key": "news_flash",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 5,
        "slide_roles": [
            "P1 封面：编辑部大标题 + 快讯标签",
            "P2 发生了什么：核心更新一览",
            "P3 关键数据/对比：新旧差异",
            "P4 谁用得上：适用人群与局限",
            "P5 结尾互动：读者看法提问",
        ],
        "typography_notes": "暖白底色 + 珊瑚红竖线大标题，视觉重点集中，适合快速同步工具更新与行业动态。",
        "image_prompt_template": "Morning sunlit wooden desk with folded newspaper, ceramic espresso cup, clean natural shadows, Fujifilm 35mm candid photography, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "AI 快讯", "title": "工具更新了这2项能力，日常省一半时间", "subtitle": "实测完更新日志后的直观感受", "swipe_hint": "往左滑看重点 →"},
        "sample_inner": {"title": "最值得关注的变化", "points": ["支持项目级固定规则｜不用每次重复交代背景", "响应速度明显加快｜长文档处理更稳"], "callout": "提醒：前提是先把规则写清楚"},
        "is_builtin": True,
    },
    "knowledge_card": {
        "theme_key": "knowledge_card",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 6,
        "slide_roles": [
            "P1 封面：清晰概念标题 + 一句解释",
            "P2 背景：为什么需要这个技术",
            "P3 原理：分步讲清工作方式",
            "P4 对比：新方案与旧方案差异",
            "P5 实操：普通人怎么用起来",
            "P6 总结：一句话带走 + 提问",
        ],
        "typography_notes": "浅靛蓝干净卡片排版，层级清晰，适合科普与知识点梳理。",
        "image_prompt_template": "Clean sunlit desk with open hardcover notebook, matte pen, subtle daylight shadow, minimalist Scandinavian study aesthetic, 35mm film photo, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "知识卡片", "title": "用大白话讲清：AI记忆库怎么工作", "subtitle": "不讲复杂公式，3分钟看懂核心思路", "swipe_hint": ""},
        "sample_inner": {"title": "核心拆解", "points": ["提取关键偏好｜只存有用的习惯和约束", "按需检索调用｜提问时只取相关几行记录"], "callout": ""},
        "is_builtin": True,
    },
    "github_project": {
        "theme_key": "github_project",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 5,
        "slide_roles": [
            "P1 封面：项目名称 + 一句话用途",
            "P2 解决什么麻烦：对比传统做法",
            "P3 核心亮点：3 个实用特性",
            "P4 上手方式：环境与部署门槛",
            "P5 适合谁：使用建议与互动",
        ],
        "typography_notes": "深色终端风卡片 + 绿色步骤标记，还原程序员日常开发工具氛围。",
        "image_prompt_template": "Candid natural daylight overhead photo of a tidy warm oak desk, silver laptop edge, ceramic mug of iced americano, open cream paper notebook with a black gel pen, Fujifilm Classic Chrome 35mm film grain, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "开源工具", "title": "本地集中管理密钥的开源小工具", "subtitle": "不用再把环境变量传来传去", "swipe_hint": ""},
        "sample_inner": {"title": "3 个实用亮点", "points": ["本地一条命令启动｜不改业务代码", "支持团队同步｜告别聊天记录翻密钥", "开源可私有部署｜数据留在自己手里"], "callout": ""},
        "is_builtin": True,
    },
    "tool_tutorial": {
        "theme_key": "tool_tutorial",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 5,
        "slide_roles": [
            "P1 封面：解决什么任务 + 耗时对比",
            "P2 准备工作：需要哪些工具/材料",
            "P3 操作步骤：STEP 1~3 分步说明",
            "P4 避坑提醒：新手容易卡住的地方",
            "P5 总结互动：适用场景提问",
        ],
        "typography_notes": "薄荷绿清新步骤条卡片（自动带 STEP 1/2/3 标记），适合分步教程。",
        "image_prompt_template": "Tidy bright home desk with open notebook, ceramic cup of tea, indoor green plant leaf shadow, natural morning light, candid 35mm photography, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "实操教程", "title": "用AI整理会议纪要，3步省下半小时", "subtitle": "照着这三步走，直接出一份干净待办", "swipe_hint": ""},
        "sample_inner": {"title": "具体操作 3 步", "points": ["逐字稿去口水话｜按议题先分段", "按人头列待办｜明确谁在何时完成", "人工核对数字人名｜两分钟快速复查"], "callout": ""},
        "is_builtin": True,
    },
    "model_benchmark": {
        "theme_key": "model_benchmark",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 5,
        "slide_roles": [
            "P1 封面：测评主题 + 对比对象",
            "P2 测试场景：真实任务条件说明",
            "P3 实测对比：优势与短板并列",
            "P4 选型建议：不同需求选谁更省心",
            "P5 互动提问：大家平时常用哪款",
        ],
        "typography_notes": "蓝青双色左边框对比卡片，奇偶条自动分色，适合模型或工具横评。",
        "image_prompt_template": "Minimalist sunlit studio table with two ceramic coffee cups and open comparison notebook, soft natural daylight, candid 35mm editorial photo, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "实测对比", "title": "写代码和写文案，这两款工具怎么选", "subtitle": "不看跑分表，只聊一周真实使用体感", "swipe_hint": ""},
        "sample_inner": {"title": "不同场景怎么选", "points": ["改老项目代码｜优先选上下文稳、改错率低的", "日常头脑风暴｜选响应快、表达自然顺口的"], "callout": ""},
        "is_builtin": True,
    },
    "trend_analysis": {
        "theme_key": "trend_analysis",
        "recommended_render_mode": "pure_note",
        "recommended_slide_count": 6,
        "slide_roles": [
            "P1 封面：衬线标题 + 观察主题",
            "P2 信号：最近看到了什么变化",
            "P3 原因：为什么会出现这个变化",
            "P4 影响：对普通人/开发者意味着什么",
            "P5 建议：现阶段可以先做什么",
            "P6 结尾：观点交流提问",
        ],
        "typography_notes": "深蓝夜读杂志风 + 衬线字体，适合深度复盘与长期趋势观察。",
        "image_prompt_template": "Warm evening desk lamp lighting on dark walnut wood table, open notebook, brass pen, quiet editorial atmosphere, 35mm film photography, no text, no letters, no neon glow",
        "sample_cover": {"kicker": "观察手记", "title": "AI小产品越来越聚焦细分小需求", "subtitle": "从大而全平台到解决一个具体麻烦", "swipe_hint": ""},
        "sample_inner": {"title": "为什么玩法变了", "points": ["工具门槛降下来｜拼功能数量已经没优势", "用户更看重省时间｜能直接交付结果才买单"], "callout": ""},
        "is_builtin": True,
    },
}


def default_config_for(kind: str, key: str) -> dict:
    if kind == "writing":
        base = WRITING_TEMPLATE_DEFAULTS.get(key) or WRITING_TEMPLATE_DEFAULTS["news_flash"]
        return copy.deepcopy(base)
    th = img_tpl.THEMES.get(key) or img_tpl.THEMES["memo_note"]
    base = VISUAL_TEMPLATE_DEFAULTS.get(key) or VISUAL_TEMPLATE_DEFAULTS["memo_note"]
    out = copy.deepcopy(base)
    out["theme_key"] = key if key in img_tpl.THEMES else out.get("theme_key", "memo_note")
    out["palette"] = {"bg": th["bg"], "fg": th["fg"], "accent": th["accent"], "accent2": th["accent2"]}
    return out


def ensure_template_config(t: ContentTemplate) -> dict:
    base = default_config_for(t.kind, t.key)
    cur = dict(t.config or {})
    merged = {**base, **cur}
    if t.kind == "visual" and not merged.get("palette"):
        merged["palette"] = base.get("palette", {})
    return merged


def seed_template_configs(db: Session) -> None:
    """Backfill rich template content into existing ContentTemplate rows without overwriting custom edits."""
    for t in db.query(ContentTemplate).all():
        cur = dict(t.config or {})
        base = default_config_for(t.kind, t.key)
        if not cur:
            t.config = base
            continue
        changed = False
        for k, v in base.items():
            if k not in cur or cur[k] in ("", None, []):
                cur[k] = v
                changed = True
        if changed:
            t.config = cur


def template_dict(t: ContentTemplate) -> dict:
    cfg = ensure_template_config(t)
    is_builtin = bool(
        cfg.get("is_builtin")
        or (t.kind == "writing" and t.key in WRITING_TEMPLATE_DEFAULTS)
        or (t.kind == "visual" and t.key in VISUAL_TEMPLATE_DEFAULTS)
    )
    return {
        "id": t.id,
        "key": t.key,
        "kind": t.kind,
        "name": t.name,
        "description": t.description,
        "config": cfg,
        "is_builtin": is_builtin,
    }


def optimize_template(template_id: int, goal: str = "") -> dict:
    """Optimize a writing or visual template (de-AI, tighten Xiaohongshu structure)."""
    with session_scope() as db:
        t = db.get(ContentTemplate, template_id)
        if not t:
            raise KeyError(template_id)
        kind, key, name = t.kind, t.key, t.name
        cfg = ensure_template_config(t)

    changes: list[str] = []
    if kind == "writing":
        skeleton = cfg.get("skeleton_body", "")
        rules = cfg.get("prompt_rules", "")
        formulas = list(cfg.get("title_formulas") or [])
        if llm.llm_available():
            try:
                out = llm.chat_json(
                    "你是小红书爆款内容主编，负责把创作模板优化得更像真人分享笔记、彻底去除 AI 味与营销号套话。\n"
                    f"禁用词：{list(writer.AI_CLICHE_WORDS)}。\n"
                    "要求：1) 保留 {占位符} 方便用户套用；2) 去掉 📌/🔥/💡/🛠️ 这类段首图标；3) 标题公式≤20字、口语自然；\n"
                    "输出 JSON：{\"prompt_rules\":优化后提示词规则,\"skeleton_body\":优化后模板骨架,\"title_formulas\":[4条标题公式],\"changes\":[改动点<=4条]}。",
                    f"模板：{name}\n额外优化方向：{goal or '去AI味、增强真人分享感与实操细节'}\n原提示词：{rules}\n原骨架：{skeleton}\n原标题公式：{formulas}",
                    max_tokens=1800,
                )
                if isinstance(out, dict) and out.get("skeleton_body"):
                    cfg["prompt_rules"] = str(out.get("prompt_rules") or rules).strip()
                    cfg["skeleton_body"] = str(out["skeleton_body"]).strip()
                    if isinstance(out.get("title_formulas"), list) and out["title_formulas"]:
                        cfg["title_formulas"] = [str(x).strip()[:24] for x in out["title_formulas"] if str(x).strip()][:4]
                    changes = [str(c) for c in (out.get("changes") or [])][:4] or ["大模型已优化模板口吻与去 AI 味结构"]
            except Exception:
                pass
        if not changes:
            new_skel, c1 = writer._rule_de_ai_rewrite(skeleton)
            new_rules, _ = writer._rule_de_ai_rewrite(rules)
            if "第一人称" not in new_rules:
                new_rules = (new_rules.rstrip("。") + "。保持第一人称真人分享口吻，禁用 AI 套话与段首图标。").strip("。")
            clean_formulas = []
            for f in formulas:
                fc, _ = writer._rule_de_ai_rewrite(f)
                clean_formulas.append(fc)
            cfg["skeleton_body"] = new_skel
            cfg["prompt_rules"] = new_rules
            if clean_formulas:
                cfg["title_formulas"] = clean_formulas
            changes = c1 + ["补充了真人第一人称约束，适配小红书去 AI 味规范"]
            if goal.strip():
                cfg["prompt_rules"] += f"（重点：{goal.strip()[:60]}）"
                changes.append(f"已融入自定义优化目标：{goal.strip()[:30]}")
    else:
        prompt_tpl = cfg.get("image_prompt_template", "")
        notes = cfg.get("typography_notes", "")
        for bad in ("Abstract premium tech illustration", "geometric shapes", "neon glow", "cyberpunk", "futuristic"):
            if bad.lower() in prompt_tpl.lower():
                prompt_tpl = re.sub(re.escape(bad), "", prompt_tpl, flags=re.I)
                changes.append(f"移除易触发 AIGC 识图的词汇：{bad}")
        if "no text" not in prompt_tpl.lower():
            prompt_tpl = prompt_tpl.rstrip(",. ") + ", realistic candid 35mm photography, natural daylight, no text, no letters, no logos, no neon glow"
            changes.append("补全自然光实拍与无文字/无霓虹约束")
        if goal.strip():
            prompt_tpl = prompt_tpl.rstrip(",. ") + f", {goal.strip()[:80]}"
            changes.append(f"已追加视觉方向：{goal.strip()[:30]}")
        if "AI" not in notes:
            notes = (notes + " 默认关闭 AI 背景生成，优先纯文字排版防 AIGC 识图。").strip()
            changes.append("更新视觉排版防识图说明")
        cfg["image_prompt_template"] = re.sub(r"\s*,\s*,+", ", ", prompt_tpl).strip(" ,")
        cfg["typography_notes"] = notes
        if not changes:
            changes = ["已校核自然实拍风提示词与留白排版规范"]

    cfg["customized"] = True
    with session_scope() as db:
        t = db.get(ContentTemplate, template_id)
        t.config = cfg
        db.flush()
        out_tpl = template_dict(t)
    return {"template": out_tpl, "changes": changes}


def _fill_skeleton(skeleton: str, topic_input: str) -> str:
    topic = (topic_input or "").strip()
    if not topic:
        return skeleton
    # Replace the first placeholder with the user's topic, keep remaining placeholders clean for editing
    filled = re.sub(r"\{[^}]{1,20}\}", topic[:36], skeleton, count=1)
    if topic not in filled:
        filled = f"最近看了一下「{topic[:40]}」，顺手整理一下重点。\n\n" + filled
    return filled


def create_work_from_template(
    template_id: int,
    topic_input: str = "",
    use_ai: bool = False,
    article_id: int | None = None,
) -> dict:
    """Create a draft article or apply a visual template directly from AssetsPage."""
    with session_scope() as db:
        t = db.get(ContentTemplate, template_id)
        if not t:
            raise KeyError(template_id)
        kind, key, name = t.kind, t.key, t.name
        cfg = ensure_template_config(t)

    if kind == "visual":
        theme_key = cfg.get("theme_key") or key
        if theme_key not in img_tpl.THEMES:
            theme_key = "memo_note"
        with session_scope() as db:
            if article_id:
                art = db.get(Article, article_id)
                if not art:
                    raise KeyError(article_id)
                art.visual_template = theme_key
                aid = art.id
                mode = "apply_visual"
            else:
                sample = cfg.get("sample_cover") or {}
                title = (topic_input.strip() or sample.get("title") or f"新笔记（{name}）")[:20]
                body = (topic_input.strip() or sample.get("subtitle") or "请在这里补充正文内容。")
                art = Article(
                    title=title,
                    title_candidates=[title],
                    hook=body[:90],
                    body=body,
                    sections={"hook": body[:90], "core": body},
                    hashtags=["AI工具", "效率提升", "经验分享"],
                    references_json=[],
                    style="trend_analysis",
                    category="AI资讯",
                    status="draft",
                    gen_mode="template",
                    visual_template=theme_key,
                )
                db.add(art)
                db.flush()
                writer.add_version(db, art, f"由视觉模板「{name}」新建")
                aid = art.id
                mode = "new_visual"
        return {"article_id": aid, "redirect": f"/visual-studio?article={aid}", "mode": mode}

    # Writing template -> create article and navigate to Editor
    topic = (topic_input or "").strip()
    formulas = [str(f).strip() for f in (cfg.get("title_formulas") or []) if str(f).strip()]
    tags = [str(h).lstrip("#").strip() for h in (cfg.get("default_hashtags") or []) if str(h).strip()][:8] or ["AI工具", "经验分享"]
    rec_visual = cfg.get("recommended_visual") or "memo_note"
    if rec_visual not in img_tpl.THEMES:
        rec_visual = "memo_note"

    data = None
    mode = "template"
    if use_ai and topic and llm.llm_available():
        try:
            steps_txt = "\n".join(f"- {s.get('label', '')}: {s.get('guide', '')}" for s in (cfg.get("structure_steps") or []))
            sysmsg = (
                f"你是小红书真实分享型作者，正在使用「{name}」模板创作笔记。\n"
                f"模板规则：{cfg.get('prompt_rules', '')}\n"
                f"结构要求：\n{steps_txt}\n"
                f"禁用词（绝对不能出现）：{list(writer.AI_CLICHE_WORDS)}。\n"
                "要求：第一人称自然聊天口吻，不要段首 📌/🔥/💡/🛠️ 图标，标题≤20字，正文≤880字。\n"
                "输出 JSON：{\"titles\":[4个标题],\"hook\":开头,\"core\":主体,\"tech\":方法或原理,\"practice\":实操建议,\"cta\":结尾提问,\"hashtags\":[5-7个话题]}。"
            )
            out = llm.chat_json(sysmsg, f"主题与素材：\n{topic}\n参考骨架：\n{cfg.get('skeleton_body', '')}", temperature=0.65, max_tokens=2600, retries=1)
            if isinstance(out, dict) and out.get("core"):
                data = out
                mode = "llm"
        except Exception:
            data = None

    if isinstance(data, dict):
        titles = [str(x).strip()[:20] for x in (data.get("titles") or []) if str(x).strip()][:4] or [topic[:20] or name[:20]]
        sec = {k: str(data.get(k, "") or "").strip() for k in ("hook", "core", "tech", "practice", "cta")}
        for k in sec:
            if sec[k]:
                sec[k], _ = writer._rule_de_ai_rewrite(sec[k])
        body = writer.assemble_body(sec)
        tags = [str(h).lstrip("#").strip() for h in (data.get("hashtags") or []) if str(h).strip()][:8] or tags
    else:
        body = _fill_skeleton(cfg.get("skeleton_body") or "", topic)
        if topic:
            raw_t = formulas[0] if formulas else f"{topic}：我的真实记录"
            t0 = re.sub(r"\{[^}]{1,20}\}", topic[:10], raw_t, count=1)
            t0 = re.sub(r"\{[^}]{1,20}\}", "这件事", t0)[:20]
            titles = [t0] + [re.sub(r"\{[^}]{1,20}\}", topic[:8], f)[:20] for f in formulas[1:4]]
        else:
            t0 = (cfg.get("example_title") or f"{name}草稿")[:20]
            titles = [t0] + [f[:20] for f in formulas[:3]]
        paras = [p.strip() for p in body.split("\n\n") if p.strip()]
        sec = {
            "hook": paras[0] if paras else "",
            "core": "\n\n".join(paras[1:-1]) if len(paras) > 2 else (paras[1] if len(paras) > 1 else body),
            "cta": paras[-1] if len(paras) > 1 else "",
        }

    with session_scope() as db:
        art = Article(
            title=titles[0][:20],
            title_candidates=titles,
            hook=sec.get("hook", "")[:160],
            body=body,
            sections=sec,
            hashtags=tags,
            references_json=[],
            style=key if key in writer.STYLES else "tech_deep_dive",
            category=cfg.get("category") or "AI资讯",
            status="draft",
            gen_mode=mode,
            visual_template=rec_visual,
        )
        db.add(art)
        db.flush()
        writer.add_version(db, art, f"套用模板「{name}」创建")
        aid = art.id
    try:
        writer.quality_check(aid)
    except Exception:
        pass
    return {"article_id": aid, "redirect": f"/editor?article={aid}", "mode": mode}


def render_template_preview(t: ContentTemplate, slide_kind: str = "cover") -> str:
    cfg = ensure_template_config(t)
    theme_key = cfg.get("theme_key") or t.key
    if theme_key not in img_tpl.THEMES:
        theme_key = "memo_note"
    if slide_kind == "inner":
        inner = cfg.get("sample_inner") or {}
        spec = {
            "title": inner.get("title") or t.name,
            "points": inner.get("points") or ["要点一｜先解决一个具体小麻烦", "要点二｜用简单流程把事情跑通"],
            "callout": inner.get("callout") or "",
        }
        return img_tpl.slide_html(theme_key, spec, "playbook", 1, 6, {})
    cover = cfg.get("sample_cover") or {}
    spec = {
        "kicker": cover.get("kicker") or t.name,
        "title": cover.get("title") or t.name,
        "subtitle": cover.get("subtitle") or t.description,
        "swipe_hint": cover.get("swipe_hint") or "",
    }
    return img_tpl.slide_html(theme_key, spec, "cover", 0, 6, {})
