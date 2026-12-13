import streamlit as st
import pandas as pd
import gspread
import plotly.express as px
import os
import json
import time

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

    import gspread
    import streamlit as st

    from google.oauth2.service_account import Credentials

    scope = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]

    service_account_info = dict(
        st.secrets["gcp_service_account"]
    )

    service_account_info.pop("type", None)

    # Fix escaped newline characters if present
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

    df = pd.DataFrame(data)

    df.columns = df.iloc[0]

    df = df.iloc[1:].reset_index(drop=True)

    df = df.replace(
        r"^\s*$",
        pd.NA,
        regex=True
    )

    return df


df = load_data()

if df.empty:

    st.error("No library data found.")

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

        raise ValueError("Invalid category.")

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
You are an intelligent personal library assistant.

You help users understand and manage their book collection.

CURRENT LIBRARY DATABASE:

{library}

INSTRUCTIONS:

1. Answer using the provided library records.
2. Never invent books.
3. Recommend books from the existing collection.
4. Explain when a requested book is unavailable.
5. Provide useful and practical answers.
6. Reply in the same language as the user.
7. Use clear formatting.
8. Do not claim to have modified Google Sheets.

USER QUESTION:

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
You are a personal book recommendation assistant.

Here is the user's book collection:

{library}

User interests:

{interest}

Recommend suitable books from the existing collection.

For each recommendation, explain:

1. Book title
2. Category
3. Why it is suitable
4. What the user may learn

Do not invent books.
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
You are a professional library data analyst.

Analyse the following library statistics:

{statistics}

Provide:

1. Overall collection analysis.
2. Largest book category.
3. Smallest book category.
4. Category imbalance.
5. Suggestions for improving the collection.

Use only the supplied statistics.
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
        title="Book Distribution by Category",
        hole=0.4
    )


def category_bar_chart():

    statistics = get_category_statistics()

    return px.bar(
        statistics,
        x="Category",
        y="Total Books",
        title="Books by Category",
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

                        "Book": book,

                        "Similar Book": existing_book,

                        "Category": category,

                        "Existing Category": existing_category,

                        "Similarity": score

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

        "Generated At": datetime.now().isoformat(),

        "Total Books": get_total_books(),

        "Category Statistics": statistics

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

st.sidebar.title("📚 Library Menu")

page = st.sidebar.radio(

    "Navigation",

    [
        "Dashboard",
        "My Books",
        "Add Books",
        "AI Assistant",
        "AI Recommendations",
        "Analytics",
        "Automation",
        "Settings"
    ]

)


# =====================================================
# SIDEBAR SEARCH
# =====================================================

search = st.sidebar.text_input(
    "🔍 Search book"
)

st.sidebar.markdown("---")

st.sidebar.metric(
    "Total Books",
    get_total_books()
)


# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":

    st.markdown(
        '<div class="title">📚 Smart Library Dashboard</div>',
        unsafe_allow_html=True
    )

    statistics = get_category_statistics()

    total_books = get_total_books()

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Total Books",
        total_books
    )

    col2.metric(
        "Categories",
        len(categories)
    )

    col3.metric(
        "Largest Category",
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

    st.subheader("📊 Category Statistics")

    st.dataframe(
        statistics,
        use_container_width=True,
        hide_index=True
    )


# =====================================================
# MY BOOKS
# =====================================================

elif page == "My Books":

    st.title("📖 My Book Collection")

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
                f"📚 Total: {len(books)} books"
            )

            if not books:

                st.info("No books found.")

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

                    with st.popover("Manage Book"):

                        st.write(book)

                        if st.button(
                            "Delete Book",
                            key=f"delete_{category}_{index}"
                        ):

                            st.session_state.delete_target = (
                                book,
                                category
                            )

    if st.session_state.delete_target:

        book, category = st.session_state.delete_target

        st.warning(
            f"Are you sure you want to delete '{book}'?"
        )

        col1, col2 = st.columns(2)

        with col1:

            if st.button("Confirm Delete"):

                if delete_book(book, category):

                    st.session_state.delete_target = None

                    st.success("Book deleted successfully!")

                    st.rerun()

        with col2:

            if st.button("Cancel"):

                st.session_state.delete_target = None

                st.rerun()


# =====================================================
# ADD BOOKS
# =====================================================

elif page == "Add Books":

    st.title("➕ Add New Book")

    new_book = st.text_input(
        "Book Title"
    )

    if st.button("🤖 AI Suggest Category"):

        if not new_book.strip():

            st.warning("Please enter a book title.")

        else:

            with st.spinner("AI analysing book..."):

                suggestion = suggest_book_category(
                    new_book
                )

                st.session_state.suggested_category = (
                    suggestion
                )

                if suggestion:

                    st.success(
                        f"AI Suggested Category: {suggestion}"
                    )

                else:

                    st.warning(
                        "AI could not determine a suitable category."
                    )

    default_category = st.session_state.suggested_category

    if default_category not in categories:

        default_category = categories[0]

    category = st.selectbox(
        "Select Category",
        categories,
        index=categories.index(default_category)
    )

    if st.button("Add Book"):

        if not new_book.strip():

            st.warning("Please enter a book title.")

        else:

            found_book, found_cat, score = find_duplicate(
                new_book
            )

            if found_book:

                st.error(
                    f"Possible duplicate: {found_book}"
                )

                st.write(
                    f"Category: {found_cat}"
                )

                st.write(
                    f"Similarity: {score:.1f}%"
                )

            else:

                try:

                    add_book(
                        new_book.strip(),
                        category
                    )

                    st.session_state.suggested_category = None

                    st.success(
                        "Book successfully added!"
                    )

                    st.rerun()

                except Exception as error:

                    st.error(
                        f"Unable to add book: {error}"
                    )


# =====================================================
# AI ASSISTANT
# =====================================================

elif page == "AI Assistant":

    st.title("🤖 AI Library Assistant")

    st.write(
        "Ask anything about your personal book collection."
    )

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):

            st.markdown(message["content"])

    if question := st.chat_input(
        "Ask your library assistant..."
    ):

        st.session_state.messages.append({

            "role": "user",

            "content": question

        })

        with st.chat_message("user"):

            st.markdown(question)

        with st.chat_message("assistant"):

            with st.spinner("AI is thinking..."):

                try:

                    answer = ask_library_ai(question)

                    st.markdown(answer)

                    st.session_state.messages.append({

                        "role": "assistant",

                        "content": answer

                    })

                except Exception as error:

                    st.error(
                        f"AI Error: {error}"
                    )


# =====================================================
# AI RECOMMENDATIONS
# =====================================================

elif page == "AI Recommendations":

    st.title("💡 AI Book Recommendations")

    interest = st.text_area(

        "What would you like to learn?",

        placeholder=(
            "Example: I want to improve my business knowledge."
        )

    )

    if st.button("Generate Recommendations"):

        if not interest.strip():

            st.warning(
                "Please describe your interests."
            )

        else:

            with st.spinner("Finding suitable books..."):

                try:

                    result = recommend_books(interest)

                    st.markdown(result)

                except Exception as error:

                    st.error(
                        f"AI Error: {error}"
                    )


# =====================================================
# ANALYTICS
# =====================================================

elif page == "Analytics":

    st.title("📊 Library Analytics")

    statistics = get_category_statistics()

    st.plotly_chart(
        category_bar_chart(),
        use_container_width=True
    )

    st.plotly_chart(
        category_chart(),
        use_container_width=True
    )

    st.subheader("Category Statistics")

    st.dataframe(
        statistics,
        use_container_width=True,
        hide_index=True
    )

    st.markdown("---")

    if st.button("🤖 Generate AI Analysis"):

        with st.spinner("AI analysing your library..."):

            try:

                result = analyse_library()

                st.markdown(result)

            except Exception as error:

                st.error(
                    f"AI Error: {error}"
                )


# =====================================================
# AUTOMATION
# =====================================================

elif page == "Automation":

    st.title("⚙️ Library Automation")

    st.write(
        "Manage automated library maintenance tasks."
    )

    # DUPLICATE DETECTION

    st.subheader("🔍 Duplicate Detection")

    if st.button("Scan Duplicate Books"):

        duplicates = scan_duplicates()

        if duplicates.empty:

            st.success(
                "No potential duplicates found."
            )

        else:

            st.warning(
                "Potential duplicate books detected."
            )

            st.dataframe(
                duplicates,
                use_container_width=True,
                hide_index=True
            )

    st.markdown("---")

    # BACKUP

    st.subheader("💾 Google Sheets Backup")

    if st.button("Create Backup"):

        filename = backup_library()

        st.success(
            "Backup successfully created!"
        )

        with open(filename, "rb") as file:

            st.download_button(

                "Download Backup",

                file,

                file_name=os.path.basename(filename),

                mime="text/csv"

            )

    st.markdown("---")

    # REPORT

    st.subheader("📄 Library Report")

    if st.button("Generate Report"):

        filename = generate_library_report()

        st.success(
            "Library report generated!"
        )

        with open(filename, "rb") as file:

            st.download_button(

                "Download Report",

                file,

                file_name="library_report.json",

                mime="application/json"

            )


# =====================================================
# SETTINGS
# =====================================================

elif page == "Settings":

    st.title("⚙️ System Settings")

    st.subheader("AI Configuration")

    st.write("AI Provider: OpenAI")

    st.write("Database: Google Sheets")

    st.write("Duplicate Detection: RapidFuzz")

    st.write("Frontend: Streamlit")

    st.markdown("---")

    if st.button("Clear AI Conversation"):

        st.session_state.messages = []

        st.success(
            "Conversation cleared."
        )

    if st.button("Refresh Library Data"):

        st.cache_data.clear()

        st.rerun()
