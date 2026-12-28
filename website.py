# =====================================================
# 📚 书橱记录系统
# Book Library Management System
# =====================================================

import streamlit as st
import pandas as pd
import gspread

from rapidfuzz import fuzz
from google.oauth2.service_account import Credentials


# =====================================================
# 1. PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="书橱记录系统",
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


try:

    sheet = connect_google_sheets()

except Exception as error:

    st.error(f"Google Sheets 连接失败：{error}")
    st.stop()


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


# =====================================================
# 4. BOOK CATEGORIES
# =====================================================

categories = [
    column
    for column in df.columns
    if str(column).strip()
]


if not categories:

    st.error("没有找到有效的书籍类别。")
    st.stop()



# =====================================================
# 5. SEARCH FUNCTION
# =====================================================

def normalize(text):
    return (
        str(text)
        .strip()
        .lower()
        .replace(" ", "")
    )


def search_books(keyword, category):

    key = normalize(keyword)

    if not key:
        return []

    books = (
        df[category]
        .dropna()
        .astype(str)
        .str.strip()
        .tolist()
    )

    exact_matches = []
    fuzzy_matches = []

    for book in books:

        book_key = normalize(book)

        # PRIORITY 1: Exact keyword / substring matching
        if key in book_key:

            exact_matches.append(book)

        else:

            # PRIORITY 2: Fuzzy matching for spelling variations
            score = max(
                fuzz.ratio(key, book_key),
                fuzz.partial_ratio(key, book_key),
                fuzz.token_set_ratio(key, book_key),
                fuzz.WRatio(key, book_key)
            )

            if score >= 85:
                fuzzy_matches.append((book, score))

    # Sort fuzzy matches by similarity
    fuzzy_matches.sort(
        key=lambda item: item[1],
        reverse=True
    )

    # Exact matches always appear first
    results = exact_matches + [
        book for book, score in fuzzy_matches
    ]

    return results

# =====================================================
# 6. CUSTOM CSS
# =====================================================

st.markdown("""
<style>

/* =========================================
   HIDE ENTIRE STREAMLIT HEADER
========================================= */

header[data-testid="stHeader"] {
    display: none !important;
    height: 0 !important;
    visibility: hidden !important;
}

div[data-testid="stToolbar"] {
    display: none !important;
}

div[data-testid="stDecoration"] {
    display: none !important;
}

.stAppHeader {
    display: none !important;
}


/* =========================================
   MAIN BACKGROUND
========================================= */

.stApp {

    background: url(
        "https://raw.githubusercontent.com/YC-910/book_system/refs/heads/Python/aquarius.png"
    );

    background-size: cover;
    background-position: center;
    background-repeat: no-repeat;
    background-attachment: fixed;

}


/* =========================================
   HIDE SIDEBAR
========================================= */

section[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"] {

    display: none !important;

}


/* =========================================
   MAIN CONTENT
========================================= */

.main .block-container {

    padding-top: 1rem !important;
    padding-left: 2rem;
    padding-right: 2rem;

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

    background: rgba(255, 255, 255, 0.8);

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
   CATEGORY TABS
========================================= */

div[data-testid="stTabs"] button {

    font-weight: 600 !important;

}


/* =========================================
   GENERAL TEXT
========================================= */

.stCaption,
.stMarkdown p {

    color: #ffffff !important;

}

</style>
""", unsafe_allow_html=True)


# =====================================================
# 8. MAIN TITLE
# =====================================================

st.title("📖 我的藏书")


# =====================================================
# 9. TOTAL BOOK COUNT
# =====================================================

total_books = sum(
    df[category].dropna().astype(str).str.strip().ne("").sum()
    for category in categories
)


# =====================================================
# 10. MAIN SECTIONS
# =====================================================

main_tabs = st.tabs([
    "📚 总数本",
    "🔍 寻找书本",
    "➕ 添加书本"
])


# =====================================================
# SECTION 1: OVERALL BOOKS
# =====================================================

with main_tabs[0]:

    st.subheader("📚 我的藏书总览")

    st.metric(
        label="Total Books / 藏书总数",
        value=f"{total_books:,} 本"
    )

    st.markdown("---")

    # HORIZONTAL CATEGORY TABS

    category_tabs = st.tabs([
        f"📂 {category} ({df[category].dropna().astype(str).str.strip().ne('').sum()})"
        for category in categories
    ])

    for index, category in enumerate(categories):

        with category_tabs[index]:

            books = (
                df[category]
                .dropna()
                .astype(str)
                .str.strip()
                .tolist()
            )

            if not books:

                st.info("这个类别暂时没有书籍。")
                continue

            # DISPLAY BOOK CARDS

            for start in range(0, len(books), 5):

                current_books = books[start:start + 5]

                columns = st.columns(5, gap="medium")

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

                if start + 5 < len(books):

                    st.markdown(
                        '<div style="height: 25px;"></div>',
                        unsafe_allow_html=True
                    )

# =====================================================
# SECTION 2: BOOK FINDER
# =====================================================

with main_tabs[1]:

    st.subheader("🔍 Book Finder")

    search = st.text_input(
        "请输入关键词搜索书籍",
        placeholder="请输入书名或关键词..."
    )

    if search.strip():

        st.markdown("---")

        all_results = []

        # SEARCH ACROSS ALL CATEGORIES
        for category in categories:

            books = search_books(
                search,
                category
            )

            all_results.extend(books)

        # REMOVE DUPLICATE RESULTS
        all_results = list(dict.fromkeys(all_results))

        total_results = len(all_results)

        if total_results > 0:

            st.success(
                f"找到 {total_results} 本相关书籍。"
            )

            # DISPLAY ALL RESULTS TOGETHER
            for start in range(0, len(all_results), 5):

                current_books = all_results[start:start + 5]
            
                columns = st.columns(5, gap="medium")
            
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
            
                # SMALL GAP BETWEEN ROWS
                if start + 5 < len(all_results):
                    st.markdown(
                        '<div style="height: 12px;"></div>',
                        unsafe_allow_html=True
                    )
        else:

            st.warning(
                f"找不到与「{search}」相关的书籍。"
            )

# =====================================================
# SECTION 3: ADD BOOKS
# =====================================================

with main_tabs[2]:

    st.subheader("➕ 添加新书")

    st.write("选择书籍类别并输入书名。")

    with st.form("add_book_form"):

        selected_category = st.selectbox(
            "选择书籍类别",
            categories
        )

        new_book = st.text_input(
            "书名",
            placeholder="请输入书名..."
        )

        submitted = st.form_submit_button(
            "➕ 添加书籍"
        )

        if submitted:

            new_book = new_book.strip()

            if not new_book:

                st.warning("请输入书名。")

            else:

                existing_books = (
                    df[selected_category]
                    .dropna()
                    .astype(str)
                    .str.strip()
                    .tolist()
                )

                if new_book in existing_books:

                    st.warning("这本书已经存在！")

                else:

                    column_index = (
                        categories.index(selected_category) + 1
                    )

                    column_values = sheet.col_values(
                        column_index
                    )

                    next_row = len(column_values) + 1

                    sheet.update_cell(
                        next_row,
                        column_index,
                        new_book
                    )

                    load_data.clear()

                    st.success(
                        f"成功添加《{new_book}》到 {selected_category}！"
                    )

                    st.rerun()


# =====================================================
# END OF APPLICATION
# =====================================================
