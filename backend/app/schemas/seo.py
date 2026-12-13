"""Pydantic schemas for Admin SEO Management, Blog CMS, and Keyword Mapping."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class BlogFAQItem(BaseModel):
    question: str = Field(..., min_length=3, max_length=300)
    answer: str = Field(..., min_length=3, max_length=2000)


class SEOBlogCreate(BaseModel):
    slug: str = Field(..., min_length=3, max_length=160)
    title: str = Field(..., min_length=5, max_length=200)
    seo_title: Optional[str] = Field(default=None, max_length=160)
    excerpt: str = Field(..., min_length=10, max_length=500)
    category: str = Field(default="E-Commerce Guides", max_length=80)
    author: str = Field(default="LabelCropper Editorial Team", max_length=100)
    read_time: str = Field(default="5 min read", max_length=40)
    primary_keyword: Optional[str] = Field(default=None, max_length=120)
    keywords: List[str] = Field(default_factory=list)
    canonical_url: Optional[str] = Field(default=None, max_length=300)
    status: str = Field(default="draft", description="draft | scheduled | published")
    scheduled_at: Optional[datetime] = None
    faqs: List[BlogFAQItem] = Field(default_factory=list)
    content: str = Field(..., min_length=20)


class SEOBlogUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=5, max_length=200)
    seo_title: Optional[str] = Field(default=None, max_length=160)
    excerpt: Optional[str] = Field(default=None, min_length=10, max_length=500)
    category: Optional[str] = Field(default=None, max_length=80)
    author: Optional[str] = Field(default=None, max_length=100)
    read_time: Optional[str] = Field(default=None, max_length=40)
    primary_keyword: Optional[str] = Field(default=None, max_length=120)
    keywords: Optional[List[str]] = None
    canonical_url: Optional[str] = Field(default=None, max_length=300)
    status: Optional[str] = Field(default=None, description="draft | scheduled | published")
    scheduled_at: Optional[datetime] = None
    faqs: Optional[List[BlogFAQItem]] = None
    content: Optional[str] = Field(default=None, min_length=20)


class SEOBlogResponse(BaseModel):
    id: str
    slug: str
    title: str
    seo_title: Optional[str] = None
    excerpt: str
    category: str
    author: str
    read_time: str
    primary_keyword: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    canonical_url: Optional[str] = None
    status: str
    scheduled_at: Optional[datetime] = None
    faqs: List[BlogFAQItem] = Field(default_factory=list)
    content: str
    created_at: datetime
    updated_at: datetime


class SEOKeywordMapCreate(BaseModel):
    keyword: str = Field(..., min_length=2, max_length=160)
    category: str = Field(default="Primary", max_length=60)
    intent: str = Field(default="Transactional", max_length=60)
    target_url: str = Field(..., min_length=1, max_length=240)
    priority: str = Field(default="P1", max_length=20)
    notes: Optional[str] = Field(default=None, max_length=400)


class SEOKeywordMapResponse(BaseModel):
    id: str
    keyword: str
    category: str
    intent: str
    target_url: str
    priority: str
    notes: Optional[str] = None
    updated_at: datetime
