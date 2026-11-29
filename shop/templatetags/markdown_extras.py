from django import template
from django.utils.safestring import mark_safe
import markdown
import nh3

register = template.Library()


@register.filter(name="markdownify")
def markdownify(value):
    if not value:
        return ""
    html = markdown.markdown(value, extensions=["fenced_code", "tables", "nl2br"])
    return mark_safe(nh3.clean(html))
