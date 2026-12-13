
import streamlit as st
import pandas as pd
import gspread
import plotly.express as px
import os
import json

from datetime import datetime
from collections import defaultdict
from rapidfuzz import fuzz
from google.oauth2.service_account import Credentials
from openai import OpenAI


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="📚 书橱记录系统",
    page_icon="📚",
    layout="wide"
)


# =====================================================
# GOOGLE SHEETS AUTHENTICATION
# =====================================================

@st.cache_resource
def connect_google_sheets():

    scope = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]

    service_account_info = dict(
        st.secrets["gcp_service_account"]
    )

    service_account_info.pop("type", None)

    private_key = service_account_info["private_key"]

    service_account_info["private_key"] = (
        private_key.replace("\\n", "\n").strip() + "\n"
    )

    creds = Credentials.from_service_account_info(
        service_account_info,
        scopes=scope
    )

    client = gspread.authorize(creds)

    spreadsheet = client.open_by_key(
        st.secrets["GOOGLE_SHEET_ID"]
    )

    return spreadsheet.worksheet("纸质书")


sheet = connect_google_sheets()


# =====================================================
# OPENAI CONFIGURATION
# =====================================================

@st.cache_resource
def get_ai_client():

    return OpenAI(
        api_key=st.secrets["OPENAI_API_KEY"]
    )


ai_client = get_ai_client()


def ask_ai(prompt):

    response = ai_client.responses.create(
        model=st.secrets["OPENAI_MODEL"],
        input=prompt
    )

    return response.output_text


# =====================================================
# LOAD GOOGLE SHEETS DATA
# =====================================================

@st.cache_data(ttl=60)
def load_data():

    data = sheet.get_all_values()

    if not data:
        return pd.DataFrame()

    data_frame = pd.DataFrame(data)

    data_frame.columns = data_frame.iloc[0]

    data_frame = data_frame.iloc[1:].reset_index(drop=True)

    data_frame = data_frame.replace(
        r"^\s*$",
        pd.NA,
        regex=True
    )

    return data_frame


df = load_data()

if df.empty:
    st.error("没有找到书籍数据。")
    st.stop()


categories = df.columns.tolist()


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def normalize(text):

    return (
        str(text)
        .strip()
        .lower()
        .replace(" ", "")
    )


def count_books(category):

    return df[category].dropna().shape[0]


def get_total_books():

    return sum(
        count_books(category)
        for category in categories
    )


# =====================================================
# BUILD BOOK INDEX
# =====================================================

def build_indexes():

    book_index = {}

    inverted_index = defaultdict(set)

    for category in categories:

        for book in df[category].dropna().tolist():

            key = normalize(book)

            book_index[key] = (
                book,
                category
            )

            for character in key:

                inverted_index[character].add(
                    (book, category)
                )

    return book_index, inverted_index


book_index, inverted_index = build_indexes()


# =====================================================
# DUPLICATE DETECTION
# =====================================================

def find_duplicate(book_name, threshold=85):

    key = normalize(book_name)

    if key in book_index:

        book, category = book_index[key]

        return book, category, 100

    candidates = set()

    for character in key:

        candidates.update(
            inverted_index.get(character, set())
        )

    best_book = None
    best_category = None
    best_score = 0

    for book, category in candidates:

        score = fuzz.ratio(
            key,
            normalize(book)
        )

        if score > best_score:

            best_book = book
            best_category = category
            best_score = score

    if best_score >= threshold:

        return (
            best_book,
            best_category,
            best_score
        )

    return None, None, 0


# =====================================================
# BOOK SEARCH
# =====================================================

def search_books(keyword, category):

    key = normalize(keyword)

    books = df[category].dropna().tolist()

    exact_results = []
    contains_results = []
    fuzzy_results = []

    for book in books:

        book_key = normalize(book)

        if book_key == key:

            exact_results.append(book)

        elif key in book_key:

            contains_results.append(book)

        else:

            score = fuzz.ratio(
                key,
                book_key
            )

            if score >= 70:

                fuzzy_results.append(
                    (book, score)
                )

    if exact_results:
        return exact_results

    if contains_results:
        return contains_results

    fuzzy_results.sort(
        key=lambda x: x[1],
        reverse=True
    )

    return [
        book
        for book, score in fuzzy_results[:10]
    ]


# =====================================================
# ADD BOOK
# =====================================================

def add_book(book_name, category):

    headers = sheet.row_values(1)

    if category not in headers:
        raise ValueError("无效的书籍类别。")

    col_index = headers.index(category) + 1

    col_values = sheet.col_values(col_index)

    next_row = len(col_values) + 1

    sheet.update_cell(
        next_row,
        col_index,
        book_name
    )

    st.cache_data.clear()


# =====================================================
# DELETE BOOK
# =====================================================

def delete_book(book_name, category):

    headers = sheet.row_values(1)

    col_index = headers.index(category) + 1

    col_values = sheet.col_values(col_index)

    for row_index, value in enumerate(
        col_values[1:],
        start=2
    ):

        if value.strip() == book_name.strip():

            sheet.update_cell(
                row_index,
                col_index,
                ""
            )

            st.cache_data.clear()

            return True

    return False


# =====================================================
# AI BOOK CATEGORY
# =====================================================

def suggest_book_category(book_name):

    prompt = f"""
You are a professional book classification assistant.

Available categories:

{categories}

Book title:

{book_name}

Identify the most suitable category.

Return ONLY one category from the provided list.

If the book cannot be classified reliably,
return Unknown.
"""

    result = ask_ai(prompt).strip()

    if result not in categories:
        return None

    return result


# =====================================================
# AI LIBRARY ASSISTANT
# =====================================================

def ask_library_ai(question):

    library = {}

    for category in categories:

        library[category] = (
            df[category].dropna().tolist()
        )

    prompt = f"""
你是一位专业的个人图书馆 AI 智能助手。

你的任务是帮助用户了解、管理和分析个人藏书。

以下是用户目前的藏书数据库：

{library}

回答规则：

1. 必须根据提供的藏书记录回答。
2. 不可以编造不存在的书籍。
3. 推荐书籍时，优先从用户现有的藏书中选择。
4. 如果用户想找的书籍不在收藏中，请明确告知。
5. 提供实用、清晰且有帮助的回答。
6. 所有回答必须使用简体中文。
7. 使用清晰的标题、列表和段落。
8. 不可以声称已经修改 Google Sheets。
9. 如果用户提出的问题与书籍无关，也应尽量提供有帮助的回答。

用户的问题：

{question}
"""

    return ask_ai(prompt)


# =====================================================
# AI BOOK RECOMMENDATIONS
# =====================================================

def recommend_books(interest):

    library = {}

    for category in categories:

        library[category] = (
            df[category].dropna().tolist()
        )

    prompt = f"""
你是一位专业的个人阅读顾问和书籍推荐助手。

以下是用户目前收藏的书籍：

{library}

用户的兴趣：

{interest}

请根据用户现有的藏书，推荐最适合阅读的书籍。

每本推荐书籍必须包含：

1. 书籍名称
2. 所属类别
3. 推荐理由
4. 阅读后可以学到什么
5. 对用户的实际帮助

重要规则：

- 只可以推荐用户现有收藏的书籍。
- 不可以编造书名或不存在的书籍。
- 如果没有适合的书籍，请诚实告知。
- 所有回答必须使用简体中文。
- 使用清晰、容易阅读的格式。
- 不要推荐数据库中不存在的书籍。

"""

    return ask_ai(prompt)


# =====================================================
# AI LIBRARY ANALYSIS
# =====================================================

def analyse_library():

    statistics = {}

    for category in categories:

        statistics[category] = count_books(category)

    prompt = f"""
你是一位专业的图书馆数据分析师。

请分析以下藏书统计数据：

{statistics}

请提供：

1. 整体藏书分析。
2. 藏书数量最多的类别。
3. 藏书数量最少的类别。
4. 各类别之间的数量差异。
5. 改善藏书结构的建议。

只能使用提供的统计数据。

请使用简体中文回答。
"""

    return ask_ai(prompt)


# =====================================================
# LIBRARY ANALYTICS
# =====================================================

def get_category_statistics():

    statistics = {}

    for category in categories:

        statistics[category] = count_books(category)

    return pd.DataFrame(
        list(statistics.items()),
        columns=["Category", "Total Books"]
    )


def category_chart():

    statistics = get_category_statistics()

    return px.pie(
        statistics,
        names="Category",
        values="Total Books",
        title="藏书类别分布",
        hole=0.4
    )


def category_bar_chart():

    statistics = get_category_statistics()

    return px.bar(
        statistics,
        x="Category",
        y="Total Books",
        title="各类别藏书数量",
        text="Total Books"
    )


# =====================================================
# AUTOMATION: DUPLICATE SCANNER
# =====================================================

def scan_duplicates():

    duplicates = []

    seen = []

    for category in categories:

        for book in df[category].dropna().tolist():

            for existing_book, existing_category in seen:

                score = fuzz.ratio(
                    normalize(book),
                    normalize(existing_book)
                )

                if score >= 95:

                    duplicates.append({

                        "书籍名称": book,

                        "相似书籍": existing_book,

                        "所属类别": category,

                        "原有类别": existing_category,

                        "相似度": score

                    })

            seen.append((book, category))

    return pd.DataFrame(duplicates)


# =====================================================
# AUTOMATION: BACKUP
# =====================================================

def backup_library():

    os.makedirs("reports", exist_ok=True)

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    filename = (
        f"reports/library_backup_{timestamp}.csv"
    )

    df.to_csv(
        filename,
        index=False,
        encoding="utf-8-sig"
    )

    return filename


# =====================================================
# AUTOMATION: GENERATE REPORT
# =====================================================

def generate_library_report():

    statistics = {}

    for category in categories:

        statistics[category] = count_books(category)

    report = {

        "生成时间": datetime.now().isoformat(),

        "书籍总数": get_total_books(),

        "类别统计": statistics

    }

    os.makedirs("reports", exist_ok=True)

    filename = "reports/library_report.json"

    with open(
        filename,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            ensure_ascii=False,
            indent=4
        )

    return filename


# =====================================================
# CUSTOM CSS
# =====================================================

st.markdown("""
<style>

/* Main application background */
.stApp {
    background: url("https://raw.githubusercontent.com/YC-910/book_system/refs/heads/Python/aquarius.png");
    background-size: cover;
    background-position: center;
    background-repeat: no-repeat;
    background-attachment: fixed;
}

/* Main content layout */
.main .block-container {
    padding-top: 1rem;
    padding-left: 2rem;
    padding-right: 2rem;
}

/* Title */
.title {
    font-size: 42px;
    font-weight: bold;
    margin-bottom: 10px;
}

/* Book cards */
.book-card {
    background: white;
    padding: 18px;
    border-radius: 14px;
    box-shadow: 0px 4px 12px rgba(0,0,0,0.15);
    text-align: center;
    font-weight: 600;
    transition: 0.2s;
    min-height: 120px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #000000;
    font-size: 16px;
    overflow-wrap: anywhere;
}

.book-card:hover {
    transform: scale(1.03);
    background: #f8f9fa;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #0f172a;
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# SESSION STATE
# =====================================================

if "messages" not in st.session_state:
    st.session_state.messages = []

if "suggested_category" not in st.session_state:
    st.session_state.suggested_category = None

if "delete_target" not in st.session_state:
    st.session_state.delete_target = None


# =====================================================
# SIDEBAR NAVIGATION
# =====================================================

st.sidebar.title("📚 我的书橱")

page = st.sidebar.radio(
    "功能导航",
    [
        "首页",
        "我的藏书",
        "添加书籍",
        "AI 智能助手",
        "AI 书籍推荐",
        "数据分析",
        "自动化管理",
        "系统设置"
    ]
)


# =====================================================
# SIDEBAR SEARCH
# =====================================================

search = st.sidebar.text_input(
    "🔍 搜索书籍"
)

st.sidebar.markdown("---")

st.sidebar.metric(
    "书籍总数",
    get_total_books()
)


# =====================================================
# DASHBOARD
# =====================================================

if page == "首页":

    st.markdown(
        '<div class="title">📚 我的智能书橱</div>',
        unsafe_allow_html=True
    )

    statistics = get_category_statistics()

    total_books = get_total_books()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "书籍总数",
        total_books
    )

    col2.metric(
        "书籍类别",
        len(categories)
    )

    col3.metric(
        "藏书最多的类别",
        statistics.sort_values(
            "Total Books",
            ascending=False
        ).iloc[0]["Category"]
    )

    st.markdown("---")

    left, right = st.columns(2)

    with left:

        st.plotly_chart(
            category_chart(),
            use_container_width=True
        )

    with right:

        st.plotly_chart(
            category_bar_chart(),
            use_container_width=True
        )

    st.subheader("📊 藏书类别统计")

    st.dataframe(
        statistics,
        use_container_width=True,
        hide_index=True
    )


# =====================================================
# MY BOOKS
# =====================================================

elif page == "我的藏书":

    st.title("📖 我的藏书")

    tabs = st.tabs(categories)

    for i, category in enumerate(categories):

        with tabs[i]:

            if search:

                books = search_books(
                    search,
                    category
                )

            else:

                books = df[category].dropna().tolist()

            st.subheader(
                f"📂 {category}"
            )

            st.write(
                f"📚 共收藏 {len(books)} 本书"
            )

            if not books:

                st.info("没有找到相关书籍。")

                continue

            cols = st.columns(5)

            for index, book in enumerate(books):

                with cols[index % 5]:

                    st.markdown(
                        f"""
                        <div class="book-card">
                            📖 {book}
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

                    with st.popover("管理书籍"):

                        st.write(book)

                        if st.button(
                            "删除书籍",
                            key=f"delete_{category}_{index}"
                        ):

                            st.session_state.delete_target = (
                                book,
                                category
                            )

    if st.session_state.delete_target:

        book, category = st.session_state.delete_target

        st.warning(
            f"确定要删除《{book}》吗？"
        )

        col1, col2 = st.columns(2)

        with col1:

            if st.button("确认删除"):

                if delete_book(book, category):

                    st.session_state.delete_target = None

                    st.success("书籍删除成功！")

                    st.rerun()

        with col2:

            if st.button("取消"):

                st.session_state.delete_target = None

                st.rerun()


# =====================================================
# ADD BOOKS
# =====================================================

elif page == "添加书籍":

    st.title("➕ 添加新书籍")

    new_book = st.text_input(
        "书籍名称"
    )

    if st.button("🤖 AI 智能分类"):

        if not new_book.strip():

            st.warning("请输入书籍名称。")

        else:

            with st.spinner("AI 正在分析书籍..."):

                try:

                    suggestion = suggest_book_category(
                        new_book
                    )

                    st.session_state.suggested_category = (
                        suggestion
                    )

                    if suggestion:

                        st.success(
                            f"AI 推荐类别：{suggestion}"
                        )

                    else:

                        st.warning(
                            "AI 暂时无法确定合适的类别。"
                        )

                except Exception as error:

                    st.error(
                        f"AI 错误：{error}"
                    )

    default_category = st.session_state.suggested_category

    if default_category not in categories:

        default_category = categories[0]

    category = st.selectbox(
        "选择书籍类别",
        categories,
        index=categories.index(default_category)
    )

    if st.button("添加书籍"):

        if not new_book.strip():

            st.warning("请输入书籍名称。")

        else:

            found_book, found_cat, score = find_duplicate(
                new_book
            )

            if found_book:

                st.error(
                    f"发现可能重复的书籍：{found_book}"
                )

                st.write(
                    f"所属类别：{found_cat}"
                )

                st.write(
                    f"相似度：{score:.1f}%"
                )

            else:

                try:

                    add_book(
                        new_book.strip(),
                        category
                    )

                    st.session_state.suggested_category = None

                    st.success(
                        "书籍添加成功！"
                    )

                    st.rerun()

                except Exception as error:

                    st.error(
                        f"无法添加书籍：{error}"
                    )


# =====================================================
# AI ASSISTANT
# =====================================================

elif page == "AI 智能助手":

    st.title("🤖 AI 个人书橱助手")

    st.write(
        "你好！我是你的个人 AI 书橱助手。"
        "你可以询问我有关藏书、书籍分类及阅读建议的问题。"
    )

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):

            st.markdown(message["content"])

    if question := st.chat_input(
        "请输入你的问题..."
    ):

        st.session_state.messages.append({
            "role": "user",
            "content": question
        })

        with st.chat_message("user"):

            st.markdown(question)

        with st.chat_message("assistant"):

            with st.spinner("AI 正在思考，请稍候..."):

                try:

                    answer = ask_library_ai(question)

                    st.markdown(answer)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer
                    })

                except Exception as error:

                    st.error(
                        f"AI 错误：{error}"
                    )


# =====================================================
# AI RECOMMENDATIONS
# =====================================================

elif page == "AI 书籍推荐":

    st.title("💡 AI 智能书籍推荐")

    st.write(
        "告诉我你感兴趣的领域，我会根据你的现有藏书，"
        "为你推荐值得阅读的书籍。"
    )

    interest = st.text_area(
        "你想学习什么？",
        placeholder="例如：我想提升商业知识、学习投资理财或改善个人成长。"
    )

    if st.button("✨ 生成书籍推荐"):

        if not interest.strip():

            st.warning(
                "请先填写你感兴趣的领域。"
            )

        else:

            with st.spinner("AI 正在为你寻找合适的书籍..."):

                try:

                    result = recommend_books(interest)

                    st.markdown(result)

                except Exception as error:

                    st.error(
                        f"AI 错误：{error}"
                    )


# =====================================================
# ANALYTICS
# =====================================================

elif page == "数据分析":

    st.title("📊 书橱数据分析")

    statistics = get_category_statistics()

    st.plotly_chart(
        category_bar_chart(),
        use_container_width=True
    )

    st.plotly_chart(
        category_chart(),
        use_container_width=True
    )

    st.subheader("藏书类别统计")

    st.dataframe(
        statistics,
        use_container_width=True,
        hide_index=True
    )

    st.markdown("---")

    if st.button("🤖 生成 AI 数据分析"):

        with st.spinner("AI 正在分析你的书橱..."):

            try:

                result = analyse_library()

                st.markdown(result)

            except Exception as error:

                st.error(
                    f"AI 错误：{error}"
                )


# =====================================================
# AUTOMATION
# =====================================================

elif page == "自动化管理":

    st.title("⚙️ 书橱自动化管理")

    st.write(
        "管理自动化书籍维护任务。"
    )

    # DUPLICATE DETECTION

    st.subheader("🔍 重复书籍检测")

    if st.button("扫描重复书籍"):

        duplicates = scan_duplicates()

        if duplicates.empty:

            st.success(
                "没有发现可能重复的书籍。"
            )

        else:

            st.warning(
                "发现可能重复的书籍！"
            )

            st.dataframe(
                duplicates,
                use_container_width=True,
                hide_index=True
            )

    st.markdown("---")

    # BACKUP

    st.subheader("💾 Google Sheets 数据备份")

    if st.button("创建数据备份"):

        filename = backup_library()

        st.success(
            "数据备份创建成功！"
        )

        with open(filename, "rb") as file:

            st.download_button(
                "下载备份文件",
                file,
                file_name=os.path.basename(filename),
                mime="text/csv"
            )

    st.markdown("---")

    # REPORT

    st.subheader("📄 书橱数据报告")

    if st.button("生成书橱报告"):

        filename = generate_library_report()

        st.success(
            "书橱报告生成成功！"
        )

        with open(filename, "rb") as file:

            st.download_button(
                "下载报告",
                file,
                file_name="library_report.json",
                mime="application/json"
            )


# =====================================================
# SETTINGS
# =====================================================

elif page == "系统设置":

    st.title("⚙️ 系统设置")

    st.subheader("AI 系统配置")

    st.write("AI 服务提供商：OpenAI")

    st.write("数据库：Google Sheets")

    st.write("重复书籍检测：RapidFuzz")

    st.write("前端框架：Streamlit")

    st.markdown("---")

    st.subheader("对话管理")

    if st.button("清除 AI 对话记录"):

        st.session_state.messages = []

        st.success(
            "AI 对话记录已清除。"
        )

    st.markdown("---")

    st.subheader("数据管理")

    if st.button("刷新书橱数据"):

        st.cache_data.clear()

        st.rerun()
