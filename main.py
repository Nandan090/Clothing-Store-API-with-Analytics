from fastapi import FastAPI, HTTPException
import os, psycopg
from psycopg.rows import dict_row
from app.db_migration import migrate_schema, seed_sample_data

DATABASE_URL = os.getenv("DATABASE_URL")

def get_conn():
    return psycopg.connect(DATABASE_URL, autocommit=True)

app = FastAPI()

# Run DB migration 
try:
    migrate_schema()
    seed_sample_data()
except Exception as e:
    print("ERROR: DB Migration failed:", str(e))

@app.get("/")
def get_root():
    return { "msg": "Clothing Store v0.2" }

# GET /categories 
@app.get("/categories")
def get_categories():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT category_id, name 
            FROM categories 
            ORDER BY category_id""")
        return cur.fetchall()

# GET /categories/{id}
@app.get("/categories/{category_id}")
def get_category(category_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT category_id, name 
            FROM categories 
            WHERE category_id = %s""", (category_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Category not found")
        return row

# POST /categories
@app.post("/categories", status_code=201)
def create_category(data: dict):
    name = data.get("name")
    if not name:
        raise HTTPException(status_code=400, detail="Missing 'name'")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            INSERT INTO categories (
                name
            ) VALUES (
                %s
            ) RETURNING category_id""", (name,))
        return cur.fetchone()

# GET all products
@app.get("/products", response_model=List[ProductOut])
def list_products():
    cursor.execute("""
        SELECT id, name, category_id, price, stock
        FROM products
        ORDER BY id
    """)
    return cursor.fetchall()

# GET single product by ID
@app.get("/products/{product_id}", response_model=ProductOut)
def get_product(product_id: int):
    cursor.execute("""
        SELECT id, name, category_id, price, stock
        FROM products
        WHERE id = %s
    """, (product_id,))
    product = cursor.fetchone()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

# POST a new product
@app.post("/products", response_model=ProductOut, status_code=201)
def create_product(data: ProductCreate):
    cursor.execute("""
        INSERT INTO products (name, category_id, price, stock)
        VALUES (%s, %s, %s, %s)
        RETURNING id, name, category_id, price, stock
    """, (data.name, data.category_id, data.price, data.stock))
    conn.commit()
    return cursor.fetchone()
