# PicSearcher

PicSearcher is a web-based image retrieval system built with Flask, Jinja2, and Tailwind CSS. Image metadata, tags, galleries, and 640-dimensional CLIP embeddings are stored together in PostgreSQL with the pgvector extension.

## Features

- Tag search with exact and fuzzy matching
- Natural-language search using M-CLIP (`XLM-Roberta-Large-Vit-B-16Plus`)
- Image-to-image similarity search using OpenCLIP (`ViT-B-16-plus-240`)
- Gallery management: create, rename, delete, set cover, batch add/remove
- Image management: upload, tag editing, likes, batch delete
- Admin user management
- Responsive light/dark UI

## Screenshots

### Login

![Login](assets/login.png)

### Search

![Search](assets/main_page.png)

### Search results

![Search results](assets/search_results.png)

### Galleries

![Galleries](assets/galleries.png)

### Images in a gallery

![Gallery images](assets/gallery_pics.png)

### Image card

![Image card](assets/card_focus.png)

## Technologies

- Flask 3.1 + Jinja2 + Tailwind CSS 3
- PostgreSQL 18 + pgvector 1.0
- PyTorch + OpenCLIP for image embeddings
- M-CLIP + Transformers for multilingual text embeddings
- psycopg 3 for database access

## Project structure

```
PicSearcher/
├── app.py                 # Flask routes, CLIP encoding, upload and vector writes
├── modules.py             # PostgreSQL access, auth, thumbnails, pgvector search
├── images.sql             # PostgreSQL schema and pgvector index
├── config.ini             # Database connection and search parameters
├── templates/             # Jinja2 pages and reusable partials
├── static/                # Tailwind CSS, JavaScript, fonts, icons
├── tools/
│   ├── create_user.py     # Create a login account
│   ├── nlp_search.py      # Command-line text/image search
│   └── img_setter/        # Image, tag, gallery and embedding importer
├── test/                  # Integration tests and benchmark scripts
├── datas/                 # Local image library (not tracked)
└── assets/                # README screenshots
```

## Installation

Python 3.11 and a local PostgreSQL server with pgvector are required. The project uses the `web` conda environment by default.

1. Clone the repository:

    ```bash
    git clone https://github.com/yourusername/PicSearcher.git
    cd PicSearcher
    ```

2. Install Python dependencies:

    ```bash
    conda activate web
    pip install -r requirements.txt
    ```

    The image and text encoders also require `open_clip_torch`, `transformers`, and `torchvision` in the same environment.

3. Create the database and enable pgvector:

    ```bash
    brew install postgresql@18 pgvector
    brew services start postgresql@18
    psql -d postgres -c "CREATE ROLE picsearcher LOGIN PASSWORD 'password';"
    psql -d postgres -c "CREATE DATABASE picsearcher OWNER picsearcher;"
    psql -d picsearcher -c "CREATE EXTENSION vector;"
    psql -U picsearcher -d picsearcher -f images.sql
    ```

    Database credentials are read from `config.ini`.

4. Import the image library metadata:

    ```bash
    python tools/img_setter/picture_tags_setter.py datas/pixabay_images
    ```

    To generate and store CLIP embeddings for the imported images:

    ```bash
    python tools/img_setter/picture_tags_setter.py datas/pixabay_images --with-embeddings
    ```

5. Create a login user:

    ```bash
    python tools/create_user.py --username admin
    ```

6. Start the application:

    ```bash
    python app.py
    ```

7. Open `http://127.0.0.1:12000`.

### Model weights

M-CLIP is loaded from the local Hugging Face cache. OpenCLIP is loaded from:

```
~/.cache/huggingface/hub/vit_b_16_plus_240-laion400m_e32-699c4b84.pt
```

The path is defined by `OPENCLIP_WEIGHTS` in `modules.py`. The application fails at startup with a clear error if the file is missing.

### Tailwind CSS

The compiled stylesheet is committed as `static/css/main.css`. To rebuild it after changing templates:

```bash
npm install
npm run create-css
```

## Usage

- Enter tags in the search bar. Enable **Exact match** for exact tag matching; leave it off for fuzzy matching.
- Enable **Natural language search** to search with a sentence; M-CLIP encodes the query and pgvector performs cosine similarity search.
- Use the image-search button to upload a query image; OpenCLIP encodes it and pgvector returns similar images.
- Open **Galleries** to browse galleries, set covers, and manage images.
- Image cards support tag editing, likes, adding to galleries, and deletion.
- Administrators can manage users from the admin page.

## Testing

Run the PostgreSQL and pgvector integration test:

```bash
python test/test_pgsql_integration.py
```

The test covers login, gallery CRUD, tag search and tag CRUD, likes, upload, pgvector similarity search, batch deletion, and user management.

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
