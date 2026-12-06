-- FastAPI account tables. Apply this file to DATABASE_URL if accounts use a
-- separate PostgreSQL database from the article database.
CREATE TABLE IF NOT EXISTS public."user" (
    id uuid PRIMARY KEY,
    email varchar(320) NOT NULL,
    hashed_password varchar(1024) NOT NULL,
    is_active boolean NOT NULL,
    is_superuser boolean NOT NULL,
    is_verified boolean NOT NULL
);

-- Older installs created the table on API startup. Keep their ids and data.
ALTER TABLE public."user" ADD COLUMN IF NOT EXISTS username varchar(32);
CREATE UNIQUE INDEX IF NOT EXISTS ix_user_email ON public."user" (email);
CREATE UNIQUE INDEX IF NOT EXISTS uq_user_username ON public."user" (lower(username));

CREATE TABLE IF NOT EXISTS public.saved_posts (
    user_id uuid REFERENCES public."user" (id) ON DELETE CASCADE,
    post_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, post_id)
);

CREATE TABLE IF NOT EXISTS public.liked_posts (
    user_id uuid REFERENCES public."user" (id) ON DELETE CASCADE,
    post_id uuid,
    PRIMARY KEY (user_id, post_id)
);

CREATE INDEX IF NOT EXISTS ix_liked_posts_post_id ON public.liked_posts (post_id);

-- FastAPI connects as the table owner and authorizes requests using its own
-- session cookie. No client policies are added to the Supabase Data API.
ALTER TABLE public."user" ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.saved_posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.liked_posts ENABLE ROW LEVEL SECURITY;
