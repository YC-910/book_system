# =====================================================
# 📚 书橱记录系统
# Book Library Management System
# =====================================================

import streamlit as st
import pandas as pd
import gspread
import plotly.express as px
import os
import json

from datetime import datetime
from rapidfuzz import fuzz
from google.oauth2.service_account import Credentials


# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="📚 书橱记录系统",
    page_icon="📚",
    layout="wide"
)


# =====================================================
# 2. GOOGLE SHEETS CONNECTION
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

    credentials = Credentials.from_service_account_info(
        service_account_info,
        scopes=scope
    )

    client = gspread.authorize(credentials)

    spreadsheet = client.open_by_key(
        st.secrets["GOOGLE_SHEET_ID"]
    )

    worksheet = spreadsheet.worksheet("纸质书")

    return worksheet


sheet = connect_google_sheets()


# =====================================================
# 3. LOAD GOOGLE SHEETS DATA
# =====================================================

@st.cache_data(ttl=60)
def load_data():

    data = sheet.get_all_values()

    if not data:
        return pd.DataFrame()

    headers = data[0]

    rows = data[1:]

    dataframe = pd.DataFrame(
        rows,
        columns=headers
    )

    dataframe = dataframe.replace(
        r"^\s*$",
        pd.NA,
        regex=True
    )

    return dataframe


df = load_data()

if df.empty and len(df.columns) == 0:

    st.error("无法读取书籍数据库，请检查 Google Sheets。")
    st.stop()


categories = [
    column
    for column in df.columns
    if str(column).strip()
]


if not categories:

    st.error("没有找到有效的书籍类别。")
    st.stop()


# =====================================================
# 4. HELPER FUNCTIONS
# =====================================================

def normalize(text):

    return (
        str(text)
        .strip()
        .lower()
        .replace(" ", "")
    )


def get_total_books():

    total = 0

    for category in categories:

        total += df[category].dropna().shape[0]

    return total


def count_books(category):

    return df[category].dropna().shape[0]


def get_category_statistics():

    statistics = []

    for category in categories:

        statistics.append({
            "书籍类别": category,
            "书籍数量": count_books(category)
        })

    return pd.DataFrame(statistics)


# =====================================================
# 5. BOOK INDEX
# =====================================================

def build_book_index():

    book_index = {}

    for category in categories:

        books = df[category].dropna().tolist()

        for book in books:

            key = normalize(book)

            book_index[key] = {
                "book": book,
                "category": category
            }

    return book_index


book_index = build_book_index()


# =====================================================
# 6. DUPLICATE DETECTION
# =====================================================

def find_duplicate(book_name, threshold=85):

    key = normalize(book_name)

    if key in book_index:

        result = book_index[key]

        return (
            result["book"],
            result["category"],
            100
        )

    best_book = None
    best_category = None
    best_score = 0

    for existing_key, result in book_index.items():

        score = fuzz.ratio(
            key,
            existing_key
        )

        if score > best_score:

            best_score = score

            best_book = result["book"]

            best_category = result["category"]

    if best_score >= threshold:

        return (
            best_book,
            best_category,
            best_score
        )

    return None, None, 0


# =====================================================
# 7. SEARCH BOOKS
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
        key=lambda item: item[1],
        reverse=True
    )

    return [
        book
        for book, score in fuzzy_results[:10]
    ]


# =====================================================
# 8. ADD BOOK
# =====================================================

def add_book(book_name, category):

    headers = sheet.row_values(1)

    if category not in headers:

        raise ValueError("找不到指定的书籍类别。")

    column_index = headers.index(category) + 1

    column_values = sheet.col_values(column_index)

    next_row = len(column_values) + 1

    sheet.update_cell(
        next_row,
        column_index,
        book_name
    )

    st.cache_data.clear()


# =====================================================
# 9. DELETE BOOK
# =====================================================

def delete_book(book_name, category):

    headers = sheet.row_values(1)

    if category not in headers:

        return False

    column_index = headers.index(category) + 1

    column_values = sheet.col_values(column_index)

    for row_index, value in enumerate(
        column_values[1:],
        start=2
    ):

        if value.strip() == book_name.strip():

            sheet.update_cell(
                row_index,
                column_index,
                ""
            )

            st.cache_data.clear()

            return True

    return False


# =====================================================
# 10. DUPLICATE SCANNER
# =====================================================

def scan_duplicates():

    duplicates = []

    seen = []

    for category in categories:

        books = df[category].dropna().tolist()

        for book in books:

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

                        "相似度": f"{score:.1f}%"

                    })

            seen.append((book, category))

    return pd.DataFrame(duplicates)


# =====================================================
# 11. DATA BACKUP
# =====================================================

def create_backup():

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    filename = f"书橱数据备份_{timestamp}.csv"

    csv_data = df.to_csv(
        index=False,
        encoding="utf-8-sig"
    )

    return filename, csv_data


# =====================================================
# 12. GENERATE JSON REPORT
# =====================================================

def generate_report():

    statistics = {}

    for category in categories:

        statistics[category] = count_books(category)

    report = {

        "系统名称": "书橱记录系统",

        "生成时间": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

        "书籍总数": get_total_books(),

        "类别总数": len(categories),

        "类别统计": statistics

    }

    return json.dumps(
        report,
        ensure_ascii=False,
        indent=4
    )


# =====================================================
# 13. CHARTS
# =====================================================

def category_pie_chart():

    statistics = get_category_statistics()

    return px.pie(
        statistics,
        names="书籍类别",
        values="书籍数量",
        title="藏书类别分布",
        hole=0.4
    )


def category_bar_chart():

    statistics = get_category_statistics()

    return px.bar(
        statistics,
        x="书籍类别",
        y="书籍数量",
        title="各类别藏书数量",
        text="书籍数量"
    )



# =====================================================
# 14. CUSTOM CSS
# =====================================================

st.markdown("""
<style>

/* =========================================
   HIDE STAR, EDIT AND GITHUB ONLY
========================================= */

/* Hide Star buttons */
button[aria-label*="star" i],
button[title*="star" i],
a[aria-label*="star" i],
a[title*="star" i] {
    display: none !important;
}

/* Hide Edit buttons */
button[aria-label*="edit" i],
button[title*="edit" i],
a[aria-label*="edit" i],
a[title*="edit" i] {
    display: none !important;
}

/* Hide GitHub logo/link */
a[href*="github.com"] {
    display: none !important;
}

/* Keep Share visible */
[data-testid="stToolbar"] button[title*="Share" i],
[data-testid="stToolbar"] button[aria-label*="Share" i] {
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
}

/* Hide GitHub only */
a[href*="github.com"] {
    display: none !important;
}

/* =========================================
   HEADER - KEEP NAVBAR FUNCTIONAL
========================================= */

/* Do not hide the header or toolbar */
header[data-testid="stHeader"] {
    background: transparent !important;
    box-shadow: none !important;
}

/* Keep toolbar visible */
[data-testid="stToolbar"] {
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
}

/* Hide only decorations */
[data-testid="stDecoration"],
[data-testid="stStatusWidget"] {
    display: none !important;
}

/* =========================================
   BOOKSHELF-STYLE NAVBAR ARROW
========================================= */

/* Collapsed sidebar arrow */
[data-testid="stSidebarCollapsedControl"] {
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
    pointer-events: auto !important;

    position: fixed !important;
    top: 70vh !important;
    bottom: auto !important;
    left: 0 !important;

    transform: translateY(-50%) !important;
    z-index: 999999 !important;
}

/* Expanded sidebar arrow */
[data-testid="stSidebarCollapseButton"] {
    display: flex !important;
    visibility: visible !important;
    opacity: 1 !important;
    pointer-events: auto !important;
}

/* Keep arrows white */
[data-testid="stSidebarCollapsedControl"] button,
[data-testid="stSidebarCollapsedControl"] button svg,
[data-testid="stSidebarCollapsedControl"] button svg path,
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stSidebarCollapseButton"] button svg,
[data-testid="stSidebarCollapseButton"] button svg path {
    color: white !important;
    fill: white !important;
    stroke: white !important;
    opacity: 1 !important;
}

/* Arrow hover effect */
[data-testid="stSidebarCollapsedControl"] button:hover,
[data-testid="stSidebarCollapseButton"] button:hover {
    opacity: 1 !important;
}

/* =========================================
   MAIN BACKGROUND
========================================= */

.stApp {
    background: url("https://raw.githubusercontent.com/YC-910/book_system/refs/heads/Python/aquarius.png");
    background-size: cover;
    background-position: center;
    background-repeat: no-repeat;
    background-attachment: fixed;
}

/* =========================================
   MAIN TITLE
========================================= */

.title {
    font-size: 42px;
    font-weight: bold;
    margin-bottom: 10px;
}

/* =========================================
   BOOK CARDS
========================================= */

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

/* =========================================
   SIDEBAR
========================================= */

section[data-testid="stSidebar"] {
    background-color: #0f172a;
}

section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span {
    color: white;
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# 15. SESSION STATE
# =====================================================

if "delete_target" not in st.session_state:

    st.session_state.delete_target = None


# =====================================================
# 16. SIDEBAR NAVIGATION
# =====================================================

st.sidebar.title("📚 我的书橱")

page = st.sidebar.radio(
    "功能导航",
    [
        "首页",
        "我的藏书",
        "添加书籍",
        "数据分析",
        "自动化管理",
        "系统设置"
    ]
)


# =====================================================
# 17. SIDEBAR SEARCH
# =====================================================

search = st.sidebar.text_input(
    "🔍 搜索书籍",
    placeholder="请输入书名..."
)

st.sidebar.markdown("---")

st.sidebar.metric(
    "📚 书籍总数",
    get_total_books()
)

st.sidebar.metric(
    "📂 书籍类别",
    len(categories)
)


# =====================================================
# 18. DASHBOARD
# =====================================================

if page == "首页":

    st.markdown(
        '<div class="title">📚 我的智能书橱</div>',
        unsafe_allow_html=True
    )

    st.write(
        "欢迎回来！这里是你的个人藏书管理中心。"
    )

    statistics = get_category_statistics()

    total_books = get_total_books()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "📚 书籍总数",
        total_books
    )

    col2.metric(
        "📂 书籍类别",
        len(categories)
    )

    if not statistics.empty:

        most_category = statistics.sort_values(
            "书籍数量",
            ascending=False
        ).iloc[0]["书籍类别"]

    else:

        most_category = "暂无数据"

    col3.metric(
        "🏆 藏书最多类别",
        most_category
    )

    st.markdown("---")

    left, right = st.columns(2)

    with left:

        st.plotly_chart(
            category_pie_chart(),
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
# 19. MY BOOKS
# =====================================================

elif page == "我的藏书":

    st.title("📖 我的藏书")

    st.write(
        "浏览、搜索及管理你的个人藏书。"
    )

    tabs = st.tabs(categories)

    for index, category in enumerate(categories):

        with tabs[index]:

            if search.strip():

                books = search_books(
                    search,
                    category
                )

            else:

                books = df[category].dropna().tolist()

            st.subheader(
                f"📂 {category} {len(books)} 本书"
            )

            if not books:

                st.info("没有找到相关书籍。")

                continue
                
            for start in range(0, len(books), 5):
            
                current_books = books[start:start + 5]
            
                columns = st.columns(5)
            
                for i, book in enumerate(current_books):
            
                    with columns[i]:
            
                        st.markdown(
                            f"""
                            <div class="book-card">
                                📖 {book}
                            </div>
                            """,
                            unsafe_allow_html=True
                        )
            
                # Add vertical spacing between rows
                st.write("")
                st.write("")

# =====================================================
# 20. ADD BOOKS
# =====================================================

elif page == "添加书籍":

    st.title("➕ 添加新书籍")

    st.write(
        "填写书籍名称并选择所属类别。"
    )

    with st.form("add_book_form"):

        new_book = st.text_input(
            "书籍名称",
            placeholder="请输入书籍名称..."
        )

        category = st.selectbox(
            "选择书籍类别",
            categories
        )

        submitted = st.form_submit_button(
            "➕ 添加书籍",
            use_container_width=True
        )

    if submitted:

        if not new_book.strip():

            st.warning("请输入书籍名称。")

        else:

            found_book, found_category, score = find_duplicate(
                new_book
            )

            if found_book:

                st.error(
                    f"发现可能重复的书籍：《{found_book}》"
                )

                st.write(
                    f"所属类别：{found_category}"
                )

                st.write(
                    f"相似度：{score:.1f}%"
                )

                st.info(
                    "请检查是否已经收藏这本书。"
                )

            else:

                try:

                    add_book(
                        new_book.strip(),
                        category
                    )

                    st.success(
                        f"《{new_book}》添加成功！"
                    )

                    st.rerun()

                except Exception as error:

                    st.error(
                        f"添加失败：{error}"
                    )


# =====================================================
# 21. ANALYTICS
# =====================================================

elif page == "数据分析":

    st.title("📊 书橱数据分析")

    st.write(
        "通过图表了解个人藏书的类别分布和数量。"
    )

    statistics = get_category_statistics()

    col1, col2 = st.columns(2)

    with col1:

        st.metric(
            "书籍总数",
            get_total_books()
        )

    with col2:

        st.metric(
            "书籍类别",
            len(categories)
        )

    st.markdown("---")

    st.subheader("📈 藏书类别分布")

    st.plotly_chart(
        category_pie_chart(),
        use_container_width=True
    )

    st.subheader("📊 各类别藏书数量")

    st.plotly_chart(
        category_bar_chart(),
        use_container_width=True
    )

    st.subheader("📋 详细数据")

    st.dataframe(
        statistics,
        use_container_width=True,
        hide_index=True
    )


# =====================================================
# 22. AUTOMATION
# =====================================================

elif page == "自动化管理":

    st.title("⚙️ 自动化管理")

    st.write(
        "管理重复书籍检测、数据备份及报告生成。"
    )

    # DUPLICATE SCANNER

    st.subheader("🔍 重复书籍检测")

    st.write(
        "检查不同类别及同一类别中可能重复的书籍。"
    )

    if st.button(
        "开始扫描重复书籍",
        use_container_width=True
    ):

        duplicates = scan_duplicates()

        if duplicates.empty:

            st.success(
                "没有发现可能重复的书籍。"
            )

        else:

            st.warning(
                f"发现 {len(duplicates)} 组可能重复的书籍。"
            )

            st.dataframe(
                duplicates,
                use_container_width=True,
                hide_index=True
            )

    st.markdown("---")

    # CSV BACKUP

    st.subheader("💾 数据备份")

    st.write(
        "将当前 Google Sheets 书籍数据导出为 CSV 文件。"
    )

    if st.button(
        "创建 CSV 数据备份",
        use_container_width=True
    ):

        try:

            filename, csv_data = create_backup()

            st.download_button(
                label="⬇️ 下载 CSV 备份",
                data=csv_data,
                file_name=filename,
                mime="text/csv",
                use_container_width=True
            )

            st.success(
                "数据备份已准备完成。"
            )

        except Exception as error:

            st.error(
                f"备份失败：{error}"
            )

    st.markdown("---")

    # JSON REPORT

    st.subheader("📄 数据报告")

    st.write(
        "生成包含书籍总数及类别统计的 JSON 报告。"
    )

    if st.button(
        "生成 JSON 报告",
        use_container_width=True
    ):

        try:

            report = generate_report()

            st.download_button(
                label="⬇️ 下载 JSON 报告",
                data=report,
                file_name="书橱数据报告.json",
                mime="application/json",
                use_container_width=True
            )

            st.success(
                "数据报告已准备完成。"
            )

        except Exception as error:

            st.error(
                f"报告生成失败：{error}"
            )


# =====================================================
# 23. SETTINGS
# =====================================================

elif page == "系统设置":

    st.title("⚙️ 系统设置")

    st.subheader("系统信息")

    st.write(
        "📚 系统名称：书橱记录系统"
    )

    st.write(
        "🗄️ 数据库：Google Sheets"
    )

    st.write(
        "🌐 前端框架：Streamlit"
    )

    st.write(
        "🔍 重复检测：RapidFuzz"
    )

    st.write(
        "📊 数据分析：Plotly"
    )

    st.markdown("---")

    st.subheader("数据库信息")

    st.write(
        f"目前书籍总数：{get_total_books()}"
    )

    st.write(
        f"目前类别数量：{len(categories)}"
    )

    st.markdown("---")

    st.subheader("数据管理")

    if st.button(
        "🔄 刷新书橱数据",
        use_container_width=True
    ):

        st.cache_data.clear()

        st.rerun()

    st.markdown("---")

    st.subheader("系统说明")

    st.info(
        """
        本系统用于个人藏书管理。

        主要功能：

        - 书籍添加及删除
        - 书籍搜索
        - 重复书籍检测
        - 藏书数据分析
        - CSV 数据备份
        - JSON 数据报告

        所有书籍数据储存在 Google Sheets。
        """
    )


# =====================================================
# END OF APPLICATION
# =====================================================
