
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
# 7. BOOKSHELF HEADER
# =====================================================

st.markdown(
    '<div class="title">📚 我的智能书橱</div>',
    unsafe_allow_html=True
)

st.write(
    "欢迎回来！这里是你的个人藏书管理中心。"
)


# =====================================================
# 8. MY BOOKS
# =====================================================

st.title("📖 我的藏书")

st.write(
    "浏览及搜索你的个人藏书。"
)


# =====================================================
# 9. SEARCH BAR
# =====================================================

search = st.text_input(
    "🔍 搜索书籍",
    placeholder="请输入书名..."
)

st.markdown("---")


# =====================================================
# 10. CATEGORY TABS
# =====================================================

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


        # =============================================
        # DISPLAY BOOK CARDS
        # =============================================

        for start in range(0, len(books), 5):

            current_books = books[start:start + 5]

            columns = st.columns(
                5,
                gap="medium"
            )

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


            # =========================================
            # GAP BETWEEN ROWS
            # =========================================

            if start + 5 < len(books):

                st.markdown(
                    '<div style="height: 25px;"></div>',
                    unsafe_allow_html=True
                )


# =====================================================
# END OF APPLICATION
# =====================================================
