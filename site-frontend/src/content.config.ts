import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';

const articles = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/articles" }),
  schema: z.object({
    title: z.string(),
    description: z.string().max(160),
    pubDate: z.coerce.date(), 
    author: z.string(),
    tags: z.array(z.string()),
    coverImage: z.string().optional(), // <-- Add .optional() here
    draft: z.boolean()
  })
});

// (Include your podcasts and news collections below)
const podcasts = defineCollection({
  loader: glob({ pattern: "**/*.md", base: "./src/content/podcasts" }),
  schema: z.object({
    title: z.string(),
    episodeNumber: z.number(),
    pubDate: z.coerce.date(),
    audioUrl: z.string(),
    duration: z.string(),
    spotifyUrl: z.string().optional(),
    youtubeUrl: z.string().optional(),
    summary: z.string(),
    coverImage: z.string().optional(), // Added this line!
  })
});

const news = defineCollection({
  // Point the loader to the new directory we established
  loader: glob({ pattern: "**/*.md", base: "./src/content/news" }),
  schema: z.object({
    title: z.string(),
    description: z.string(),
    pubDate: z.coerce.date(), // Automatically parses the YYYY-MM-DD string into a Date object
    author: z.string().optional(),
    tags: z.array(z.string()),
    draft: z.boolean().default(false),
    sourceName: z.string().optional(),
  })
});

export const collections = { articles, podcasts, news };