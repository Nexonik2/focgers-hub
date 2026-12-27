import { defineCollection } from 'astro:content';
import { z } from 'astro/zod';
import { glob } from 'astro/loaders';

const chapterSchema = z.object({
  title: z.string(),
  timestamp: z.number(),
  label: z.string(),
});

const articles = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/articles' }),
  schema: z.object({
    title: z.string(),
    description: z.string().max(160),
    pubDate: z.coerce.date(),
    author: z.string(),
    authorHandle: z.string().optional(),
    sourceUrl: z.string().optional(),
    sourceName: z.string().optional(),
    tags: z.array(z.string()),
    coverImage: z.string().optional(),
    draft: z.boolean().default(false),
  }),
});

const podcasts = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/podcasts' }),
  schema: z.object({
    title: z.string(),
    episodeNumber: z.number().default(0),
    pubDate: z.coerce.date(),
    audioUrl: z.string(),
    duration: z.string(),
    appleUrl: z.string().optional(),
    spotifyUrl: z.string().optional(),
    youtubeUrl: z.string().optional(),
    summary: z.string(),
    coverImage: z.string().optional(),
    chapters: z.array(chapterSchema).default([]),
  }),
});

const news = defineCollection({
  loader: glob({ pattern: '**/*.md', base: './src/content/news' }),
  schema: z.object({
    title: z.string(),
    description: z.string(),
    excerpt: z.string().optional(),
    pubDate: z.coerce.date(),
    author: z.string().optional(),
    authorHandle: z.string().optional(),
    postId: z.string().optional(),
    sourceUrl: z.string().optional(),
    articleSlug: z.string().optional(),
    likes: z.number().optional(),
    retweets: z.number().optional(),
    hasMedia: z.boolean().default(false),
    tags: z.array(z.string()),
    draft: z.boolean().default(false),
    sourceName: z.string().optional(),
  }),
});

export const collections = { articles, podcasts, news };
