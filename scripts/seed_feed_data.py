#!/usr/bin/env python3
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def request_json(method, base_url, path, payload=None, token=None):
    headers = {"Accept": "application/json"}
    data = None

    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        headers=headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(request) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"{method} {path} failed with {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"{method} {path} failed: {exc.reason}") from exc

    if not body.strip():
        return {}

    return json.loads(body)


def create_user(base_url, username, email, password):
    response = request_json(
        "POST",
        base_url,
        "/users",
        {
            "user": {
                "username": username,
                "email": email,
                "password": password,
            }
        },
    )
    return response["user"]


def follow_user(base_url, token, username):
    request_json(
        "POST",
        base_url,
        f"/profiles/{urllib.parse.quote(username)}/follow",
        token=token,
    )


def create_article(base_url, token, index, run_id, author_name, tags):
    article_number = index + 1
    visibility = "feed" if author_name.startswith("followed") else "outside"
    response = request_json(
        "POST",
        base_url,
        "/articles",
        {
            "article": {
                "title": f"Feed Seed {run_id} Article {article_number:02d}",
                "description": f"{visibility} article from {author_name}",
                "body": (
                    f"Seeded article {article_number:02d} for /articles/feed tests. "
                    f"Author group: {author_name}. Tags: {', '.join(tags)}."
                ),
                "tagList": tags,
            }
        },
        token=token,
    )
    return response["article"]


def add_comment(base_url, token, slug, body):
    request_json(
        "POST",
        base_url,
        f"/articles/{urllib.parse.quote(slug)}/comments",
        {"comment": {"body": body}},
        token=token,
    )


def favorite_article(base_url, token, slug):
    request_json(
        "POST",
        base_url,
        f"/articles/{urllib.parse.quote(slug)}/favorite",
        token=token,
    )


def dedupe(values):
    seen = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def build_feed_query(limit, tag=""):
    return urllib.parse.urlencode(
        {
            "tag": tag,
            "author": "",
            "favorited": "",
            "limit": limit,
            "offset": 0,
        }
    )


def build_tags(index, run_id, author_name):
    base_tags = [
        "dotnet",
        "aspnetcore",
        "cqrs",
        "mediatr",
        "swagger",
        "sqlite",
        "testing",
        "api",
        "feed",
        "comments",
    ]
    return dedupe(
        [
            base_tags[index % len(base_tags)],
            base_tags[(index + 3) % len(base_tags)],
            f"topic-{index % 10}",
            f"batch-{index // 10 + 1}",
            author_name,
            f"run-{run_id}",
        ]
    )


def create_accounts(base_url, prefix, run_id, followed_authors, outsider_authors, password):
    reader = create_user(
        base_url,
        f"{prefix}-reader-{run_id}",
        f"{prefix}-reader-{run_id}@example.com",
        password,
    )

    followed = []
    for index in range(followed_authors):
        label = f"followed-{index + 1}"
        followed.append(
            create_user(
                base_url,
                f"{prefix}-{label}-{run_id}",
                f"{prefix}-{label}-{run_id}@example.com",
                password,
            )
        )

    outsiders = []
    for index in range(outsider_authors):
        label = f"outside-{index + 1}"
        outsiders.append(
            create_user(
                base_url,
                f"{prefix}-{label}-{run_id}",
                f"{prefix}-{label}-{run_id}@example.com",
                password,
            )
        )

    for author in followed:
        follow_user(base_url, reader["token"], author["username"])

    return reader, followed, outsiders


def seed_articles(base_url, reader, followed, outsiders, article_count, run_id):
    feed_visible_count = article_count if not outsiders else max(1, round(article_count * 0.8))
    articles = []
    comment_authors = [reader, *followed, *outsiders]

    for index in range(article_count):
        if index < feed_visible_count:
            author = followed[index % len(followed)]
            author_name = f"followed-{index % len(followed) + 1}"
        else:
            author = outsiders[(index - feed_visible_count) % len(outsiders)]
            author_name = f"outside-{(index - feed_visible_count) % len(outsiders) + 1}"

        tags = build_tags(index, run_id, author_name)
        article = create_article(
            base_url,
            author["token"],
            index,
            run_id,
            author_name,
            tags,
        )

        if index < feed_visible_count and index % 4 == 0:
            favorite_article(base_url, reader["token"], article["slug"])

        if index % 3 == 0:
            commenter = comment_authors[index % len(comment_authors)]
            add_comment(
                base_url,
                commenter["token"],
                article["slug"],
                f"Comment 1 on article {index + 1:02d} from {commenter['username']}.",
            )

        if index % 5 == 0:
            commenter = comment_authors[(index + 1) % len(comment_authors)]
            add_comment(
                base_url,
                commenter["token"],
                article["slug"],
                f"Comment 2 on article {index + 1:02d} from {commenter['username']}.",
            )

        articles.append(article)
        time.sleep(0.02)

    return articles, feed_visible_count


def parse_args():
    parser = argparse.ArgumentParser(
        description="Seed RealWorld API data for /articles/feed testing."
    )
    parser.add_argument("--base-url", default="http://localhost:5000")
    parser.add_argument("--article-count", type=int, default=50)
    parser.add_argument("--followed-authors", type=int, default=5)
    parser.add_argument("--outsider-authors", type=int, default=3)
    parser.add_argument("--password", default="FeedSeed123!")
    parser.add_argument("--prefix", default="feedseed")
    parser.add_argument("--run-id", default=time.strftime("%Y%m%d%H%M%S"))
    args = parser.parse_args()

    if args.article_count < 1:
        raise SystemExit("--article-count must be at least 1")
    if args.followed_authors < 1:
        raise SystemExit("--followed-authors must be at least 1")
    if args.outsider_authors < 0:
        raise SystemExit("--outsider-authors cannot be negative")

    return args


def main():
    args = parse_args()
    reader, followed, outsiders = create_accounts(
        args.base_url,
        args.prefix,
        args.run_id,
        args.followed_authors,
        args.outsider_authors,
        args.password,
    )

    articles, feed_visible_count = seed_articles(
        args.base_url,
        reader,
        followed,
        outsiders,
        args.article_count,
        args.run_id,
    )

    sample_tag = f"topic-{(feed_visible_count - 1) % 10}"
    feed_response = request_json(
        "GET",
        args.base_url,
        f"/articles/feed?{build_feed_query(20)}",
        token=reader["token"],
    )
    tag_filtered_feed_response = request_json(
        "GET",
        args.base_url,
        f"/articles/feed?{build_feed_query(20, sample_tag)}",
        token=reader["token"],
    )

    summary = {
        "baseUrl": args.base_url,
        "runId": args.run_id,
        "password": args.password,
        "reader": {
            "username": reader["username"],
            "email": reader["email"],
            "token": reader["token"],
        },
        "followedAuthors": [user["username"] for user in followed],
        "outsiderAuthors": [user["username"] for user in outsiders],
        "articlesCreated": len(articles),
        "feedVisibleArticles": feed_visible_count,
        "outsideFeedArticles": len(articles) - feed_visible_count,
        "sampleTag": sample_tag,
        "feedPreviewCount": feed_response.get("articlesCount"),
        "tagFilteredFeedPreviewCount": tag_filtered_feed_response.get("articlesCount"),
        "latestFeedSlugs": [article["slug"] for article in feed_response.get("articles", [])[:5]],
    }

    print(json.dumps(summary, indent=2))
    print()
    print("Sample checks:")
    print(
        "curl -s "
        f"-H 'Authorization: Bearer {reader['token']}' "
        f"'{args.base_url.rstrip('/')}/articles/feed?{build_feed_query(10)}'"
    )
    print(
        "curl -s "
        f"-H 'Authorization: Bearer {reader['token']}' "
        f"'{args.base_url.rstrip('/')}/articles/feed?{build_feed_query(10, sample_tag)}'"
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
