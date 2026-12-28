"""What the user did to get a page ready. It's done again before every check, see steps.py."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Words = Annotated[str, StringConstraints(max_length=100)]
Selector = Annotated[str, StringConstraints(min_length=1, max_length=2000)]
Name = Annotated[str, StringConstraints(max_length=500)]


class Hop(BaseModel):
    """A part of the way to an element. The last one leads to the element itself."""

    selector: Selector
    into: Literal["frame", "shadow"] | None = None


class Tap(BaseModel):
    do: Literal["tap"] = "tap"
    path: Annotated[list[Hop], Field(min_length=1, max_length=20)]
    tag: Name
    words: Words  # what it says. "" for a button that is only an icon
    label: Words  # what it says about itself to those who can't see it
    place: tuple[int, int] | None = None  # where in the element, if it's larger than a button
    needed: bool = True  # or else it's fine if it isn't there, as with a popup
    careful: bool = False  # the user was asked. At most once in a check


class Scroll(BaseModel):
    do: Literal["scroll"] = "scroll"


class Hide(BaseModel):
    do: Literal["hide"] = "hide"
    selector: Selector
    tag: Name
    id: Name
    classes: Annotated[list[Name], Field(max_length=20)]
    words: Words


Step = Annotated[Tap | Scroll | Hide, Field(discriminator="do")]
