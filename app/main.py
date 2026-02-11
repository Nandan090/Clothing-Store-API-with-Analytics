# app/main.py
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, EmailStr
from typing import List, Optional
import os, psycopg
from psycopg.rows import dict_row
from app.db_migration import migrate_schema, seed_sample_data
from app.auth import (
    hash_password, verify_password, create_access_token,
    get_current_user, require_admin, require_customer
)
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

def get_conn():
    # Retry loop in case Postgres is not ready
    for attempt in range(1, 6):
        try:
            conn = psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row)
            print("INFO: DB connection successful.")
            return conn
        except Exception as e:
            print("WARNING: DB not ready, retrying...")
            import time
            time.sleep(1)
    raise Exception("ERROR: Could not connect to database after retries.")

app = FastAPI(title="Clothing Store API v0.4")

# Run DB migration and seed data
try:
    migrate_schema()
    seed_sample_data()
except Exception as e:
    print("ERROR: DB Migration failed:", str(e))

# --------------------------
# Pydantic models
# --------------------------
class CategoryOut(BaseModel):
    category_id: int
    name: str

class ProductOut(BaseModel):
    product_id: int
    name: str
    category_name: str
    price: float
    stock: int

class OrderCreate(BaseModel):
    user_id: int
    product_id: int
    quantity: int

class OrderItemOut(BaseModel):
    product_name: str
    unit_price: float
    quantity: int
    total_price: float

class OrderOut(BaseModel):
    order_id: int
    user_id: int
    items: List[OrderItemOut]
    order_total: float

class UserStats(BaseModel):
    user_id: int
    name: str
    order_count: int
    total_spent: float

class ProductStats(BaseModel):
    product_id: int
    name: str
    units_sold: int
    turnover: float

# --------------------------
# Authentication models
# --------------------------
class UserRegister(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class UserOut(BaseModel):
    user_id: int
    name: str
    email: str
    role: str

# --------------------------
# Root
# --------------------------
@app.get("/")
def get_root():
    return {"msg": "Clothing Store API v0.4"}

# --------------------------
# Authentication
# --------------------------
@app.post("/users", status_code=201, response_model=UserOut)
def register_user(user: UserRegister):
    """Register a new user"""
    with get_conn() as conn, conn.cursor() as cur:
        # Check if email already exists
        cur.execute("SELECT customer_id FROM customers WHERE email = %s", (user.email,))
        if cur.fetchone():
            raise HTTPException(status_code=400, detail="Email already registered")
        
        # Hash password
        hashed_password = hash_password(user.password)
        
        # Insert new user
        cur.execute("""
            INSERT INTO customers (first_name, last_name, email, password, role)
            VALUES (%s, %s, %s, %s, 'customer')
            RETURNING customer_id, first_name, last_name, email, role
        """, (user.first_name, user.last_name, user.email, hashed_password))
        
        result = cur.fetchone()
        return {
            "user_id": result["customer_id"],
            "name": f"{result['first_name']} {result['last_name']}",
            "email": result["email"],
            "role": result["role"]
        }

@app.post("/users/login", response_model=Token)
def login(credentials: UserLogin):
    """Login and get JWT token"""
    with get_conn() as conn, conn.cursor() as cur:
        # Get user by email
        cur.execute("""
            SELECT customer_id, password, role 
            FROM customers 
            WHERE email = %s
        """, (credentials.email,))
        
        user = cur.fetchone()
        
        if not user or not user["password"]:
            raise HTTPException(
                status_code=401,
                detail="Incorrect email or password"
            )
        
        # Verify password
        if not verify_password(credentials.password, user["password"]):
            raise HTTPException(
                status_code=401,
                detail="Incorrect email or password"
            )
        
        # Create JWT token
        access_token = create_access_token(
            data={"sub": str(user["customer_id"]), "role": user["role"]}
        )
        
        return {"access_token": access_token, "token_type": "bearer"}

@app.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, current_user: dict = Depends(require_admin)):
    """Delete a user (admin only)"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM customers WHERE customer_id = %s RETURNING customer_id", (user_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="User not found")
    return None

# --------------------------
# Categories
# --------------------------
@app.get("/categories", response_model=List[CategoryOut])
def get_categories():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT category_id, name FROM categories ORDER BY category_id")
        return cur.fetchall()

@app.get("/categories/{category_id}", response_model=CategoryOut)
def get_category(category_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT category_id, name FROM categories WHERE category_id = %s", (category_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Category not found")
        return row

@app.post("/categories", status_code=201, response_model=CategoryOut)
def create_category(data: dict, current_user: dict = Depends(require_admin)):
    """Create a new category (admin only)"""
    name = data.get("name")
    if not name:
        raise HTTPException(status_code=400, detail="Missing 'name'")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO categories (name) VALUES (%s) RETURNING category_id, name", (name,))
        return cur.fetchone()

# --------------------------
# Products
# --------------------------
@app.get("/products", response_model=List[ProductOut])
def get_products():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT p.product_id, p.name, c.name AS category_name, p.price, p.stock
            FROM products p
            LEFT JOIN categories c ON c.category_id = p.category_id
            ORDER BY p.product_id
        """)
        return cur.fetchall()

# --------------------------
# Orders
# --------------------------
@app.post("/orders", status_code=201, response_model=OrderOut)
def create_order(order: OrderCreate, current_user: dict = Depends(require_customer)):
    """Create a new order (logged in customers only)"""
    user_id = order.user_id
    product_id = order.product_id
    quantity = order.quantity

    with get_conn() as conn, conn.cursor() as cur:
        # Lock product row
        cur.execute("""
            SELECT name, price, stock
            FROM products
            WHERE product_id = %s
            FOR UPDATE
        """, (product_id,))
        product = cur.fetchone()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found")

        if product["stock"] < quantity:
            raise HTTPException(status_code=400, detail="Insufficient stock")

        # Create order
        cur.execute("INSERT INTO orders (user_id) VALUES (%s) RETURNING order_id", (user_id,))
        order_id = cur.fetchone()["order_id"]

        # Insert order item
        total_price = product["price"] * quantity
        cur.execute("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price)
            VALUES (%s, %s, %s, %s)
        """, (order_id, product_id, quantity, product["price"]))

        # Update stock
        cur.execute("""
            UPDATE products
            SET stock = stock - %s
            WHERE product_id = %s
        """, (quantity, product_id))

        # Return order details
        return {
            "order_id": order_id,
            "user_id": user_id,
            "items": [{
                "product_name": product["name"],
                "unit_price": product["price"],
                "quantity": quantity,
                "total_price": total_price
            }],
            "order_total": total_price
        }

@app.get("/orders", response_model=List[OrderOut])
def get_orders(current_user: dict = Depends(require_customer)):
    """Get orders (customers see only their own orders, admins see all)"""
    with get_conn() as conn, conn.cursor() as cur:
        # If admin, show all orders; if customer, show only their orders
        if current_user["role"] == "admin":
            where_clause = ""
            params = ()
        else:
            where_clause = "WHERE o.customer_id = %s"
            params = (current_user["user_id"],)
        
        cur.execute(f"""
            SELECT o.order_id, o.customer_id,
                   p.name AS product_name,
                   oi.unit_price,
                   oi.quantity,
                   (oi.unit_price * oi.quantity) AS total_price
            FROM orders o
            JOIN order_items oi ON o.order_id = oi.order_id
            JOIN products p ON oi.product_id = p.product_id
            {where_clause}
            ORDER BY o.order_id
        """, params)
        rows = cur.fetchall()
        
        # Group by order_id
        orders_dict = {}
        for row in rows:
            order_id = row["order_id"]
            if order_id not in orders_dict:
                orders_dict[order_id] = {
                    "order_id": order_id,
                    "user_id": row["customer_id"],  # Use customer_id as user_id
                    "items": [],
                    "order_total": 0.0
                }
            orders_dict[order_id]["items"].append({
                "product_name": row["product_name"],
                "unit_price": float(row["unit_price"]),
                "quantity": row["quantity"],
                "total_price": float(row["total_price"])
            })
            orders_dict[order_id]["order_total"] += float(row["total_price"])
        
        return list(orders_dict.values())

# --------------------------
# Statistics (Admin only)
# --------------------------
@app.get("/statistics/users", response_model=List[UserStats])
def get_user_statistics(current_user: dict = Depends(require_admin)):
    """Get user statistics (admin only)"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT u.user_id, u.name,
                   COUNT(o.order_id) AS order_count,
                   COALESCE(SUM(oi.unit_price * oi.quantity), 0) AS total_spent
            FROM users u
            LEFT JOIN orders o ON u.user_id = o.customer_id
            LEFT JOIN order_items oi ON o.order_id = oi.order_id
            GROUP BY u.user_id, u.name
            ORDER BY total_spent DESC
        """)
        return cur.fetchall()

@app.get("/statistics/products", response_model=List[ProductStats])
def get_product_statistics(current_user: dict = Depends(require_admin)):
    """Get product statistics (admin only)"""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT p.product_id, p.name,
                   COALESCE(SUM(oi.quantity), 0) AS units_sold,
                   COALESCE(SUM(oi.unit_price * oi.quantity), 0) AS turnover
            FROM products p
            LEFT JOIN order_items oi ON p.product_id = oi.product_id
            GROUP BY p.product_id, p.name
            ORDER BY turnover DESC
        """)
        return cur.fetchall()