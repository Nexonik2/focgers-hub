import rss from '@astrojs/rss';
import type { APIContext } from 'astro';
import { getCollection } from 'astro:content';
import { SITE } from '../config/site';
import { getPlainSummary } from '../utils/podcasts';

export async function GET(context: APIContext) {
  const [podcasts, news, articles] = await Promise.all([
    getCollection('podcasts'),
    getCollection('news', ({ data }) => !data.draft),
    getCollection('articles', ({ data }) => !data.draft),
  ]);

  const items = [
    ...podcasts.map((ep) => ({
      title: `[Podcast] ${ep.data.title}`,
      pubDate: ep.data.pubDate,
      description: getPlainSummary(ep.data.summary, 320),
      link: `/podcasts/${ep.id}/`,
    })),
    ...news.map((post) => ({
      title: post.data.title,
      pubDate: post.data.pubDate,
      description: post.data.excerpt ?? post.data.description,
      link: `/news/${post.id}/`,
    })),
    ...articles.map((article) => ({
      title: article.data.title,
      pubDate: article.data.pubDate,
      description: article.data.description,
      link: `/articles/${article.id}/`,
    })),
  ].sort((a, b) => b.pubDate.valueOf() - a.pubDate.valueOf());

  return rss({
    title: SITE.name,
    description: SITE.description,
    site: context.site ?? SITE.url,
    items,
  });
}
