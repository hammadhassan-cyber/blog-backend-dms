import os
import sqlite3
import hashlib
import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from tkinter.scrolledtext import ScrolledText
from fpdf import FPDF


DB_FILE = "blog.db"
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "Admin@123"


class DatabaseManager:
    def __init__(self, db_path=DB_FILE):
        self.db_path = db_path
        self.connection = sqlite3.connect(self.db_path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()
        self._create_default_admin()

    def _create_schema(self):
        cursor = self.connection.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                registered_at TEXT NOT NULL
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                author_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                tags TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(author_id) REFERENCES users(id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                commenter_name TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(post_id) REFERENCES posts(id)
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                post_id INTEGER NOT NULL,
                vote INTEGER NOT NULL,
                UNIQUE(user_id, post_id),
                FOREIGN KEY(user_id) REFERENCES users(id),
                FOREIGN KEY(post_id) REFERENCES posts(id)
            )
            """
        )
        self.connection.commit()

    def _create_default_admin(self):
        if not self.get_user_by_username(ADMIN_USERNAME):
            self.add_user(ADMIN_USERNAME, ADMIN_PASSWORD, "Platform Administrator", is_admin=True)

    def add_user(self, username, password, full_name, is_admin=False):
        password_hash = self._hash_password(password)
        registered_at = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
        cursor = self.connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (username, password_hash, full_name, is_admin, registered_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (username, password_hash, full_name, int(is_admin), registered_at),
            )
            self.connection.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None

    def authenticate_user(self, username, password):
        user = self.get_user_by_username(username)
        if not user:
            return None
        if self._verify_password(user["password_hash"], password):
            return user
        return None

    @staticmethod
    def _hash_password(password, salt=None):
        salt = salt or os.urandom(16)
        hash_bytes = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
        return f"{salt.hex()}:{hash_bytes.hex()}"

    @staticmethod
    def _verify_password(stored_hash, password):
        try:
            salt_hex, digest_hex = stored_hash.split(":")
            salt = bytes.fromhex(salt_hex)
            test_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
            return test_hash.hex() == digest_hex
        except Exception:
            return False

    def get_user_by_username(self, username):
        cursor = self.connection.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
        return cursor.fetchone()

    def get_user_by_id(self, user_id):
        cursor = self.connection.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        return cursor.fetchone()

    def get_all_users(self):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT u.id, u.username, u.full_name, u.is_admin, u.registered_at,"
            " (SELECT COUNT(*) FROM posts p WHERE p.author_id = u.id) AS post_count"
            " FROM users u ORDER BY u.username"
        )
        return cursor.fetchall()

    def add_post(self, title, content, author_id, category, tags):
        timestamp = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
        cursor = self.connection.cursor()
        cursor.execute(
            "INSERT INTO posts (title, content, author_id, category, tags, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title, content, author_id, category, tags, timestamp, timestamp),
        )
        self.connection.commit()
        return cursor.lastrowid

    def update_post(self, post_id, title, content, category, tags):
        updated_at = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
        cursor = self.connection.cursor()
        cursor.execute(
            "UPDATE posts SET title = ?, content = ?, category = ?, tags = ?, updated_at = ?"
            " WHERE id = ?",
            (title, content, category, tags, updated_at, post_id),
        )
        self.connection.commit()
        return cursor.rowcount

    def delete_post(self, post_id):
        cursor = self.connection.cursor()
        cursor.execute("DELETE FROM comments WHERE post_id = ?", (post_id,))
        cursor.execute("DELETE FROM votes WHERE post_id = ?", (post_id,))
        cursor.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        self.connection.commit()
        return cursor.rowcount

    def get_post_by_id(self, post_id):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT p.*, u.username AS author,"
            " COALESCE(SUM(CASE WHEN v.vote = 1 THEN 1 END), 0) AS likes,"
            " COALESCE(SUM(CASE WHEN v.vote = -1 THEN 1 END), 0) AS dislikes,"
            " (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count"
            " FROM posts p"
            " JOIN users u ON p.author_id = u.id"
            " LEFT JOIN votes v ON p.id = v.post_id"
            " WHERE p.id = ?"
            " GROUP BY p.id",
            (post_id,),
        )
        return cursor.fetchone()

    def _build_search_filter(self, search_keyword, category_filter):
        conditions = []
        values = []
        if search_keyword:
            search_pattern = f"%{search_keyword}%"
            conditions.append("(p.title LIKE ? OR p.content LIKE ? OR p.tags LIKE ?)")
            values.extend([search_pattern, search_pattern, search_pattern])
        if category_filter and category_filter != "All":
            conditions.append("p.category = ?")
            values.append(category_filter)
        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        return where_clause, values

    def count_posts(self, search_keyword=None, category_filter=None):
        where_clause, values = self._build_search_filter(search_keyword, category_filter)
        cursor = self.connection.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM posts p{where_clause}", values)
        return cursor.fetchone()[0]

    def search_posts(self, search_keyword=None, category_filter=None, limit=5, offset=0):
        where_clause, values = self._build_search_filter(search_keyword, category_filter)
        cursor = self.connection.cursor()
        query = (
            "SELECT p.id, p.title, p.category, p.tags, p.created_at, p.updated_at, u.username AS author,"
            " COALESCE(SUM(CASE WHEN v.vote = 1 THEN 1 END), 0) AS likes,"
            " COALESCE(SUM(CASE WHEN v.vote = -1 THEN 1 END), 0) AS dislikes,"
            " (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count"
            " FROM posts p"
            " JOIN users u ON p.author_id = u.id"
            " LEFT JOIN votes v ON p.id = v.post_id"
            f"{where_clause}"
            " GROUP BY p.id"
            " ORDER BY p.created_at DESC"
            " LIMIT ? OFFSET ?"
        )
        values.extend([limit, offset])
        cursor.execute(query, values)
        return cursor.fetchall()

    def get_categories(self):
        cursor = self.connection.cursor()
        cursor.execute("SELECT DISTINCT category FROM posts ORDER BY category")
        return [row[0] for row in cursor.fetchall()]

    def add_comment(self, post_id, commenter_name, message):
        timestamp = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
        cursor = self.connection.cursor()
        cursor.execute(
            "INSERT INTO comments (post_id, commenter_name, message, created_at)"
            " VALUES (?, ?, ?, ?)",
            (post_id, commenter_name, message, timestamp),
        )
        self.connection.commit()
        return cursor.lastrowid

    def get_comments_for_post(self, post_id):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT id, commenter_name, message, created_at"
            " FROM comments WHERE post_id = ? ORDER BY created_at DESC",
            (post_id,),
        )
        return cursor.fetchall()

    def get_comments(self):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT c.id, p.title AS post_title, c.commenter_name, c.message, c.created_at"
            " FROM comments c"
            " JOIN posts p ON c.post_id = p.id"
            " ORDER BY c.created_at DESC"
        )
        return cursor.fetchall()

    def set_vote(self, user_id, post_id, vote):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT vote FROM votes WHERE user_id = ? AND post_id = ?",
            (user_id, post_id),
        )
        existing = cursor.fetchone()
        if existing:
            if existing["vote"] == vote:
                cursor.execute(
                    "DELETE FROM votes WHERE user_id = ? AND post_id = ?",
                    (user_id, post_id),
                )
                self.connection.commit()
                return "removed"
            cursor.execute(
                "UPDATE votes SET vote = ? WHERE user_id = ? AND post_id = ?",
                (vote, user_id, post_id),
            )
        else:
            cursor.execute(
                "INSERT INTO votes (user_id, post_id, vote) VALUES (?, ?, ?)",
                (user_id, post_id, vote),
            )
        self.connection.commit()
        return "added"

    def get_user_posts(self, user_id):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT * FROM posts WHERE author_id = ? ORDER BY created_at DESC", (user_id,)
        )
        return cursor.fetchall()

    def delete_user(self, user_id):
        cursor = self.connection.cursor()
        cursor.execute("SELECT COUNT(*) FROM posts WHERE author_id = ?", (user_id,))
        if cursor.fetchone()[0] > 0:
            return False
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.connection.commit()
        return cursor.rowcount > 0

    def delete_comment(self, comment_id):
        cursor = self.connection.cursor()
        cursor.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
        self.connection.commit()
        return cursor.rowcount

    def get_all_posts(self):
        cursor = self.connection.cursor()
        cursor.execute(
            "SELECT p.id, p.title, u.username AS author, p.category, p.tags, p.content, p.created_at, p.updated_at"
            " FROM posts p JOIN users u ON p.author_id = u.id ORDER BY p.created_at DESC"
        )
        return cursor.fetchall()


class BlogApp:
    POSTS_PER_PAGE = 5

    def __init__(self, root):
        self.root = root
        self.root.title("Blog Backend Data Management System")
        self.root.geometry("1100x700")
        self.root.minsize(1000, 680)
        self.db = DatabaseManager()
        self.current_user = None
        self.current_page = 1
        self.selected_post_id = None
        self.search_keyword = ""
        self.category_filter = "All"
        self.total_posts = 0
        self.max_page = 1

        self.style = ttk.Style()
        self.style.configure("TButton", padding=8)
        self.style.configure("TLabel", padding=4)
        self.style.configure("TEntry", padding=4)
        self.style.configure("Treeview", rowheight=24)

        self._build_frames()
        self._build_login_frame()
        self._build_main_frame()
        self._build_admin_frame()
        self.show_frame(self.login_frame)

    def _build_frames(self):
        self.login_frame = ttk.Frame(self.root, padding=20)
        self.main_frame = ttk.Frame(self.root, padding=10)
        self.admin_frame = ttk.Frame(self.root, padding=10)
        for frame in (self.login_frame, self.main_frame, self.admin_frame):
            frame.grid(row=0, column=0, sticky="nsew")
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

    def _build_login_frame(self):
        title = ttk.Label(self.login_frame, text="Blog Manager Login", font=("Segoe UI", 20, "bold"))
        title.pack(pady=(0, 24))

        form_frame = ttk.Frame(self.login_frame, padding=16, relief="ridge")
        form_frame.pack(pady=10, ipadx=20, ipady=10)

        ttk.Label(form_frame, text="Username:").grid(row=0, column=0, sticky="w")
        self.username_entry = ttk.Entry(form_frame, width=30)
        self.username_entry.grid(row=0, column=1, pady=8)

        ttk.Label(form_frame, text="Password:").grid(row=1, column=0, sticky="w")
        self.password_entry = ttk.Entry(form_frame, width=30, show="*")
        self.password_entry.grid(row=1, column=1, pady=8)

        login_button = ttk.Button(form_frame, text="Login", command=self.login)
        login_button.grid(row=2, column=0, columnspan=2, pady=(12, 8), sticky="ew")

        ttk.Separator(self.login_frame, orient="horizontal").pack(fill="x", pady=16)

        register_title = ttk.Label(self.login_frame, text="New User Registration", font=("Segoe UI", 14, "bold"))
        register_title.pack(pady=(0, 12))

        reg_frame = ttk.Frame(self.login_frame, padding=16, relief="ridge")
        reg_frame.pack(pady=10, ipadx=20, ipady=10)

        ttk.Label(reg_frame, text="Full Name:").grid(row=0, column=0, sticky="w")
        self.reg_fullname_entry = ttk.Entry(reg_frame, width=30)
        self.reg_fullname_entry.grid(row=0, column=1, pady=8)

        ttk.Label(reg_frame, text="Username:").grid(row=1, column=0, sticky="w")
        self.reg_username_entry = ttk.Entry(reg_frame, width=30)
        self.reg_username_entry.grid(row=1, column=1, pady=8)

        ttk.Label(reg_frame, text="Password:").grid(row=2, column=0, sticky="w")
        self.reg_password_entry = ttk.Entry(reg_frame, width=30, show="*")
        self.reg_password_entry.grid(row=2, column=1, pady=8)

        register_button = ttk.Button(reg_frame, text="Register", command=self.register_user)
        register_button.grid(row=3, column=0, columnspan=2, pady=(12, 0), sticky="ew")

    def _build_main_frame(self):
        header = ttk.Frame(self.main_frame)
        header.pack(fill="x", pady=(0, 10))

        self.welcome_label = ttk.Label(header, text="", font=("Segoe UI", 16, "bold"))
        self.welcome_label.pack(side="left")

        logout_button = ttk.Button(header, text="Logout", command=self.logout)
        logout_button.pack(side="right")

        body = ttk.Frame(self.main_frame)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        nav_frame = ttk.Frame(body, relief="ridge", padding=12)
        nav_frame.grid(row=0, column=0, sticky="ns", padx=(0, 10), pady=4)

        actions = [
            ("Create Post", self.open_create_post_dialog),
            ("View Posts", self.load_posts),
            ("Edit Post", self.open_edit_post_dialog),
            ("Delete Post", self.delete_selected_post),
            ("Add Comment", self.open_add_comment_dialog),
            ("View Comments", self.open_comments_window),
            ("Profile", self.show_profile),
            ("Admin Panel", self.open_admin_panel),
            ("Export PDF", self.export_posts_pdf),
        ]

        for idx, (title, command) in enumerate(actions):
            button = ttk.Button(nav_frame, text=title, width=18, command=command)
            button.grid(row=idx, column=0, pady=4, sticky="ew")

        content_frame = ttk.Frame(body)
        content_frame.grid(row=0, column=1, sticky="nsew")
        content_frame.rowconfigure(3, weight=1)
        content_frame.columnconfigure(0, weight=1)

        filter_frame = ttk.Frame(content_frame, padding=(0, 0, 0, 12))
        filter_frame.grid(row=0, column=0, sticky="ew")

        ttk.Label(filter_frame, text="Search:").grid(row=0, column=0, padx=(0, 6))
        self.search_entry = ttk.Entry(filter_frame, width=28)
        self.search_entry.grid(row=0, column=1, padx=(0, 12))
        self.search_entry.bind("<Return>", lambda event: self.search_posts())

        ttk.Label(filter_frame, text="Category:").grid(row=0, column=2, padx=(0, 6))
        self.category_combo = ttk.Combobox(filter_frame, values=["All"], state="readonly", width=26)
        self.category_combo.current(0)
        self.category_combo.grid(row=0, column=3, padx=(0, 12))
        self.category_combo.bind("<<ComboboxSelected>>", lambda event: self.search_posts())

        filter_button = ttk.Button(filter_frame, text="Refresh", command=self.search_posts)
        filter_button.grid(row=0, column=4, padx=(0, 6))

        vote_frame = ttk.Frame(content_frame, padding=(0, 0, 0, 12))
        vote_frame.grid(row=1, column=0, sticky="ew")

        self.like_button = ttk.Button(vote_frame, text="Like 👍", command=lambda: self.vote_post(1))
        self.like_button.pack(side="left", padx=(0, 8))
        self.dislike_button = ttk.Button(vote_frame, text="Dislike 👎", command=lambda: self.vote_post(-1))
        self.dislike_button.pack(side="left")

        self.post_note_label = ttk.Label(content_frame, text="Select a post from the list to view details.")
        self.post_note_label.grid(row=2, column=0, sticky="w", pady=(0, 8))

        list_frame = ttk.Frame(content_frame, relief="ridge")
        list_frame.grid(row=3, column=0, sticky="nsew")
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)

        columns = ("ID", "Title", "Author", "Category", "Tags", "Created", "Likes", "Dislikes", "Comments")
        self.post_tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        for col in columns:
            self.post_tree.heading(col, text=col)
            self.post_tree.column(col, anchor="w", width=110 if col == "Title" else 85)
        self.post_tree.column("Title", width=210)
        self.post_tree.bind("<<TreeviewSelect>>", self.on_post_selected)
        self.post_tree.grid(row=0, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.post_tree.yview)
        self.post_tree.configure(yscroll=scrollbar.set)
        scrollbar.grid(row=0, column=1, sticky="ns")

        pagination_frame = ttk.Frame(content_frame, padding=(0, 10, 0, 0))
        pagination_frame.grid(row=4, column=0, sticky="ew")

        self.page_label = ttk.Label(pagination_frame, text="Page 1 of 1")
        self.page_label.pack(side="left")

        prev_button = ttk.Button(pagination_frame, text="Previous", command=self.previous_page)
        prev_button.pack(side="right", padx=(0, 8))
        next_button = ttk.Button(pagination_frame, text="Next", command=self.next_page)
        next_button.pack(side="right")

    def _build_admin_frame(self):
        title = ttk.Label(self.admin_frame, text="Admin Content Management", font=("Segoe UI", 18, "bold"))
        title.pack(pady=(0, 14))

        header = ttk.Frame(self.admin_frame)
        header.pack(fill="x", pady=(0, 10))
        back_button = ttk.Button(header, text="Back", command=lambda: self.show_frame(self.main_frame))
        back_button.pack(side="left")

        tab_control = ttk.Notebook(self.admin_frame)
        tab_control.pack(fill="both", expand=True)

        self.user_tab = ttk.Frame(tab_control)
        self.post_tab = ttk.Frame(tab_control)
        self.comment_tab = ttk.Frame(tab_control)

        tab_control.add(self.user_tab, text="Users")
        tab_control.add(self.post_tab, text="Posts")
        tab_control.add(self.comment_tab, text="Comments")

        self._build_admin_user_tab()
        self._build_admin_post_tab()
        self._build_admin_comment_tab()

    def _build_admin_user_tab(self):
        top = ttk.Frame(self.user_tab, padding=8)
        top.pack(fill="x")
        refresh = ttk.Button(top, text="Refresh Users", command=self.populate_user_table)
        refresh.pack(side="left")
        delete_user = ttk.Button(top, text="Delete Selected User", command=self.delete_selected_user)
        delete_user.pack(side="right")

        cols = ("ID", "Username", "Full Name", "Admin", "Registered", "Posts")
        self.user_tree = ttk.Treeview(self.user_tab, columns=cols, show="headings", selectmode="browse")
        for col in cols:
            self.user_tree.heading(col, text=col)
            self.user_tree.column(col, anchor="w", width=120)
        self.user_tree.pack(fill="both", expand=True, pady=8)

    def _build_admin_post_tab(self):
        top = ttk.Frame(self.post_tab, padding=8)
        top.pack(fill="x")
        refresh = ttk.Button(top, text="Refresh Posts", command=self.populate_admin_post_table)
        refresh.pack(side="left")
        delete_post = ttk.Button(top, text="Delete Selected Post", command=self.delete_admin_selected_post)
        delete_post.pack(side="right")

        cols = ("ID", "Title", "Author", "Category", "Created")
        self.admin_post_tree = ttk.Treeview(self.post_tab, columns=cols, show="headings", selectmode="browse")
        for col in cols:
            self.admin_post_tree.heading(col, text=col)
            self.admin_post_tree.column(col, anchor="w", width=150)
        self.admin_post_tree.pack(fill="both", expand=True, pady=8)

    def _build_admin_comment_tab(self):
        top = ttk.Frame(self.comment_tab, padding=8)
        top.pack(fill="x")
        refresh = ttk.Button(top, text="Refresh Comments", command=self.populate_comment_table)
        refresh.pack(side="left")
        delete_comment = ttk.Button(top, text="Delete Selected Comment", command=self.delete_selected_comment)
        delete_comment.pack(side="right")

        cols = ("ID", "Post", "Commenter", "Message", "Created")
        self.comment_tree = ttk.Treeview(self.comment_tab, columns=cols, show="headings", selectmode="browse")
        for col in cols:
            self.comment_tree.heading(col, text=col)
            self.comment_tree.column(col, anchor="w", width=140)
        self.comment_tree.pack(fill="both", expand=True, pady=8)

    def clear_entries(self):
        self.username_entry.delete(0, tk.END)
        self.password_entry.delete(0, tk.END)
        self.reg_fullname_entry.delete(0, tk.END)
        self.reg_username_entry.delete(0, tk.END)
        self.reg_password_entry.delete(0, tk.END)

    def show_frame(self, frame):
        frame.tkraise()

    def login(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        if not username or not password:
            self.show_error("Please enter both username and password.")
            return
        user = self.db.authenticate_user(username, password)
        if not user:
            self.show_error("Login failed: invalid credentials.")
            return
        self.current_user = user
        self.current_page = 1
        self.update_profile_header()
        self.reset_filters()
        self.load_posts()
        self.show_frame(self.main_frame)
        self.clear_entries()

    def register_user(self):
        full_name = self.reg_fullname_entry.get().strip()
        username = self.reg_username_entry.get().strip()
        password = self.reg_password_entry.get().strip()
        if not full_name or not username or not password:
            self.show_error("Please complete every registration field.")
            return
        if len(password) < 6:
            self.show_error("Password must be at least 6 characters long.")
            return
        if self.db.add_user(username, password, full_name) is None:
            self.show_error("Registration failed: username already exists.")
            return
        self.show_info("User account created successfully. You may now log in.")
        self.reg_fullname_entry.delete(0, tk.END)
        self.reg_username_entry.delete(0, tk.END)
        self.reg_password_entry.delete(0, tk.END)

    def logout(self):
        self.current_user = None
        self.current_page = 1
        self.selected_post_id = None
        self.show_frame(self.login_frame)

    def update_profile_header(self):
        self.welcome_label.config(
            text=f"Welcome, {self.current_user['full_name']} ({self.current_user['username']})"
        )

    def reset_filters(self):
        self.search_keyword = ""
        self.category_filter = "All"
        self.search_entry.delete(0, tk.END)
        self.refresh_category_options()

    def refresh_category_options(self):
        categories = ["All"] + self.db.get_categories()
        self.category_combo.config(values=categories)
        self.category_combo.set(self.category_filter)

    def load_posts(self):
        self.refresh_category_options()
        self.search_posts()

    def search_posts(self):
        self.search_keyword = self.search_entry.get().strip()
        self.category_filter = self.category_combo.get() or "All"
        self.current_page = 1
        self._refresh_post_display()

    def _refresh_post_display(self):
        self.post_tree.delete(*self.post_tree.get_children())
        offset = (self.current_page - 1) * self.POSTS_PER_PAGE
        posts = self.db.search_posts(
            self.search_keyword, self.category_filter, self.POSTS_PER_PAGE, offset
        )
        self.total_posts = self.db.count_posts(self.search_keyword, self.category_filter)
        self.max_page = max(1, (self.total_posts + self.POSTS_PER_PAGE - 1) // self.POSTS_PER_PAGE)
        for post in posts:
            self.post_tree.insert(
                "",
                "end",
                iid=str(post["id"]),
                values=(
                    post["id"],
                    post["title"],
                    post["author"],
                    post["category"],
                    post["tags"],
                    post["created_at"],
                    post["likes"],
                    post["dislikes"],
                    post["comment_count"],
                ),
            )
        self.page_label.config(text=f"Page {self.current_page} of {self.max_page} | {self.total_posts} posts")
        self.post_note_label.config(text="Select a post from the list to view details.")
        self.selected_post_id = None

    def on_post_selected(self, event):
        selection = self.post_tree.selection()
        if not selection:
            return
        post_id = int(selection[0])
        self.selected_post_id = post_id
        post = self.db.get_post_by_id(post_id)
        if not post:
            return
        details = (
            f"Title: {post['title']}\n"
            f"Author: {post['author']}\n"
            f"Category: {post['category']}\n"
            f"Tags: {post['tags']}\n"
            f"Created: {post['created_at']}\n"
            f"Updated: {post['updated_at']}\n"
            f"Likes: {post['likes']}   Dislikes: {post['dislikes']}   Comments: {post['comment_count']}\n\n"
            f"{post['content']}"
        )
        self.post_note_label.config(text=details)

    def open_create_post_dialog(self):
        if not self.current_user:
            self.show_error("Login before creating a post.")
            return
        self._open_post_form("Create New Post")

    def open_edit_post_dialog(self):
        if not self.selected_post_id:
            self.show_error("Please select a post to edit.")
            return
        post = self.db.get_post_by_id(self.selected_post_id)
        if not post:
            self.show_error("Selected post could not be found.")
            return
        if post["author"] != self.current_user["username"] and not self.current_user["is_admin"]:
            self.show_error("Only the author or admin can edit this post.")
            return
        self._open_post_form("Edit Post", post)

    def _open_post_form(self, title, post=None):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry("640x560")
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Title:").grid(row=0, column=0, sticky="w")
        title_entry = ttk.Entry(frame, width=60)
        title_entry.grid(row=0, column=1, pady=8, sticky="ew")

        ttk.Label(frame, text="Category:").grid(row=1, column=0, sticky="w")
        category_entry = ttk.Entry(frame, width=40)
        category_entry.grid(row=1, column=1, pady=8, sticky="w")

        ttk.Label(frame, text="Tags (comma separated):").grid(row=2, column=0, sticky="w")
        tags_entry = ttk.Entry(frame, width=40)
        tags_entry.grid(row=2, column=1, pady=8, sticky="w")

        ttk.Label(frame, text="Content:").grid(row=3, column=0, sticky="nw")
        content_text = ScrolledText(frame, width=66, height=18)
        content_text.grid(row=3, column=1, pady=8, sticky="ew")

        if post:
            title_entry.insert(0, post["title"])
            category_entry.insert(0, post["category"])
            tags_entry.insert(0, post["tags"])
            content_text.insert("1.0", post["content"])

        def save_post():
            title_value = title_entry.get().strip()
            category_value = category_entry.get().strip()
            tags_value = tags_entry.get().strip()
            content_value = content_text.get("1.0", tk.END).strip()
            if not title_value or not category_value or not content_value:
                self.show_error("Title, category, and content are required.")
                return
            if post:
                self.db.update_post(post["id"], title_value, content_value, category_value, tags_value)
                self.show_info("Post updated successfully.")
            else:
                self.db.add_post(title_value, content_value, self.current_user["id"], category_value, tags_value)
                self.show_info("New post created successfully.")
            dialog.destroy()
            self.load_posts()

        submit_button = ttk.Button(frame, text="Save", command=save_post)
        submit_button.grid(row=4, column=1, sticky="e", pady=(10, 0))

        frame.columnconfigure(1, weight=1)

    def delete_selected_post(self):
        if not self.selected_post_id:
            self.show_error("Select a post before trying to delete.")
            return
        post = self.db.get_post_by_id(self.selected_post_id)
        if not post:
            self.show_error("Selected post not found.")
            return
        if post["author"] != self.current_user["username"] and not self.current_user["is_admin"]:
            self.show_error("Only the author or admin can delete this post.")
            return
        if messagebox.askyesno("Confirm Delete", "Delete the selected post permanently?"):
            self.db.delete_post(self.selected_post_id)
            self.show_info("Post deleted.")
            self.load_posts()

    def open_add_comment_dialog(self):
        if not self.selected_post_id:
            self.show_error("Select a post before adding a comment.")
            return
        post = self.db.get_post_by_id(self.selected_post_id)
        if not post:
            self.show_error("Selected post not found.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Add Comment")
        dialog.geometry("520x340")
        dialog.transient(self.root)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=f"Commenting on: {post['title']}", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Your Name:").pack(anchor="w", pady=(14, 0))
        name_entry = ttk.Entry(frame, width=50)
        name_entry.pack(fill="x", pady=8)

        ttk.Label(frame, text="Message:").pack(anchor="w")
        message_text = ScrolledText(frame, width=60, height=10)
        message_text.pack(fill="both", pady=8)

        def save_comment():
            name = name_entry.get().strip()
            message = message_text.get("1.0", tk.END).strip()
            if not name or not message:
                self.show_error("Both name and message are required.")
                return
            self.db.add_comment(self.selected_post_id, name, message)
            self.show_info("Comment added successfully.")
            dialog.destroy()
            self.load_posts()

        save_button = ttk.Button(frame, text="Submit Comment", command=save_comment)
        save_button.pack(anchor="e")

    def open_comments_window(self):
        if not self.selected_post_id:
            self.show_error("Select a post to view comments.")
            return
        comments = self.db.get_comments_for_post(self.selected_post_id)
        dialog = tk.Toplevel(self.root)
        dialog.title("Post Comments")
        dialog.geometry("620x420")
        dialog.transient(self.root)

        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)

        title_label = ttk.Label(frame, text="Comments", font=("Segoe UI", 14, "bold"))
        title_label.pack(anchor="w")

        comment_frame = ttk.Frame(frame)
        comment_frame.pack(fill="both", expand=True, pady=(10, 0))

        comment_list = tk.Listbox(comment_frame, width=96, height=18)
        comment_list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(comment_frame, orient="vertical", command=comment_list.yview)
        scrollbar.pack(side="right", fill="y")
        comment_list.config(yscrollcommand=scrollbar.set)

        if not comments:
            comment_list.insert(tk.END, "No comments yet. Be the first to add one!")
        else:
            for comment in comments:
                entry = (
                    f"{comment['commenter_name']} ({comment['created_at']}): {comment['message']}"
                )
                comment_list.insert(tk.END, entry)

    def show_profile(self):
        posts = self.db.get_user_posts(self.current_user["id"])
        post_titles = "\n".join([f"- {post['title']} ({post['created_at']})" for post in posts])
        message = (
            f"Username: {self.current_user['username']}\n"
            f"Full Name: {self.current_user['full_name']}\n"
            f"Registered At: {self.current_user['registered_at']}\n"
            f"Admin: {'Yes' if self.current_user['is_admin'] else 'No'}\n"
            f"Total Posts: {len(posts)}\n\n"
            f"Recent posts:\n{post_titles if post_titles else 'No posts yet.'}"
        )
        messagebox.showinfo("User Profile", message)

    def vote_post(self, vote_value):
        if not self.selected_post_id:
            self.show_error("Select a post to like or dislike.")
            return
        if not self.current_user:
            self.show_error("Please log in before voting.")
            return
        state = self.db.set_vote(self.current_user["id"], self.selected_post_id, vote_value)
        if state == "removed":
            self.show_info("Vote removed.")
        else:
            self.show_info("Vote recorded.")
        self.load_posts()
        self.on_post_selected(None)

    def previous_page(self):
        if self.current_page <= 1:
            return
        self.current_page -= 1
        self._refresh_post_display()

    def next_page(self):
        if self.current_page >= self.max_page:
            return
        self.current_page += 1
        self._refresh_post_display()

    def open_admin_panel(self):
        if not self.current_user or not self.current_user["is_admin"]:
            self.show_error("Admin access required.")
            return
        self.populate_user_table()
        self.populate_admin_post_table()
        self.populate_comment_table()
        self.show_frame(self.admin_frame)

    def populate_user_table(self):
        self.user_tree.delete(*self.user_tree.get_children())
        for user in self.db.get_all_users():
            self.user_tree.insert(
                "",
                "end",
                iid=str(user["id"]),
                values=(
                    user["id"],
                    user["username"],
                    user["full_name"],
                    "Yes" if user["is_admin"] else "No",
                    user["registered_at"],
                    user["post_count"],
                ),
            )

    def populate_admin_post_table(self):
        self.admin_post_tree.delete(*self.admin_post_tree.get_children())
        for post in self.db.get_all_posts():
            self.admin_post_tree.insert(
                "",
                "end",
                iid=str(post["id"]),
                values=(post["id"], post["title"], post["author"], post["category"], post["created_at"]),
            )

    def populate_comment_table(self):
        self.comment_tree.delete(*self.comment_tree.get_children())
        for comment in self.db.get_comments():
            self.comment_tree.insert(
                "",
                "end",
                iid=str(comment["id"]),
                values=(
                    comment["id"],
                    comment["post_title"],
                    comment["commenter_name"],
                    comment["message"],
                    comment["created_at"],
                ),
            )

    def delete_selected_user(self):
        selected = self.user_tree.selection()
        if not selected:
            self.show_error("Select a user to delete.")
            return
        selected_id = int(selected[0])
        if selected_id == self.current_user["id"]:
            self.show_error("You cannot delete your own admin account from here.")
            return
        if messagebox.askyesno("Delete User", "Remove the selected user? Their posts must be deleted first."):
            success = self.db.delete_user(selected_id)
            if success:
                self.show_info("User deleted successfully.")
                self.populate_user_table()
            else:
                self.show_error("Cannot delete user while they still have posts.")

    def delete_admin_selected_post(self):
        selected = self.admin_post_tree.selection()
        if not selected:
            self.show_error("Select a post to delete.")
            return
        post_id = int(selected[0])
        if messagebox.askyesno("Delete Post", "Delete this post permanently?"):
            self.db.delete_post(post_id)
            self.show_info("Post deleted.")
            self.populate_admin_post_table()
            self.load_posts()

    def delete_selected_comment(self):
        selected = self.comment_tree.selection()
        if not selected:
            self.show_error("Select a comment to delete.")
            return
        comment_id = int(selected[0])
        if messagebox.askyesno("Delete Comment", "Remove this comment permanently?"):
            self.db.delete_comment(comment_id)
            self.show_info("Comment deleted.")
            self.populate_comment_table()

    def export_posts_pdf(self):
        posts = self.db.search_posts(self.search_keyword, self.category_filter, limit=1000, offset=0)
        if not posts:
            self.show_error("No posts available to export.")
            return
        filename = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")],
            title="Export Posts to PDF",
        )
        if not filename:
            return
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 12, "Blog Posts Export", ln=True, align="C")
        pdf.ln(6)
        pdf.set_font("Helvetica", size=11)

        for post in posts:
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 8, f"Title: {post['title']}")
            pdf.set_font("Helvetica", size=11)
            pdf.multi_cell(
                0,
                7,
                f"Author: {post['author']} | Category: {post['category']} | Tags: {post['tags']} | Created: {post['created_at']}",
            )
            post_content = self.db.get_post_by_id(post["id"])["content"]
            pdf.multi_cell(0, 7, f"{post_content}")
            pdf.ln(6)
        try:
            pdf.output(filename)
            self.show_info(f"Posts exported to {filename}")
        except Exception as error:
            self.show_error(f"Unable to export PDF: {error}")

    def show_error(self, message):
        messagebox.showerror("Error", message)

    def show_info(self, message):
        messagebox.showinfo("Info", message)


if __name__ == "__main__":
    root = tk.Tk()
    app = BlogApp(root)
    root.mainloop()
