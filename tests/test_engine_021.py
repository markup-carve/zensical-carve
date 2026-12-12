"""The Carve 0.2.1 punctuation contract reaches Zensical pages."""

from zensical_carve import render


def test_release_cut_arrows() -> None:
    source = "<=> <==> ---> <--- <---> ===> <=== <===>\n"
    assert "<p>&lt;=&gt; ⇔ ⟶ ⟵ ⟷ ⟹ ⟸ ⟺</p>" in render(source)
