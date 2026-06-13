-- CaloriAI — Initial Database Setup Script
-- This runs automatically when PostgreSQL container starts for the first time.

-- Enable UUID extension for gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";  -- For fuzzy text search on food names

-- Create indexes for performance (Alembic will handle the actual table creation)
