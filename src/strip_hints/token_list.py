#!/usr/bin/env python2
# -*- coding: utf-8 -*-
"""

Classes for tokens and list of tokens that can be operated on similar to Python
strings.

"""

from __future__ import print_function, division, absolute_import
import re
import sys
import tokenize
import io
import codecs
import contextlib
import locale

tok_name = tokenize.tok_name # A dict mapping token values to names.
version = sys.version_info[0]

if version == 2:
    call_tokenize = tokenize.generate_tokens
    # See pages below for mod to sys.stdout to avoid unicode errors.
    #http://blog.mathieu-leplatre.info/python-utf-8-print-fails-when-redirecting-stdout.html
    #https://wiki.python.org/moin/PrintFails
    sys.stdout = codecs.getwriter(locale.getpreferredencoding())(sys.stdout)
    import StringIO
else:
    call_tokenize = tokenize.tokenize

#
# Low-level utility functions.
#

def get_textfile_stream(filename, encoding):
    """Open a file in read only mode using the encoding `encoding`.  Return
    a text stream with a reader compatible with `tokenize.tokenize`."""
    if version == 2:
        stream = io.open(filename, "r", encoding=encoding)
        return stream
    else:
        byte_stream = open(filename, "rb")
        return byte_stream

def get_string_stream(string, encoding):
    """Open and return a string stream with a file-like `readline()` interface."""
    if version == 2:
        stream = StringIO.StringIO(string)
        return stream
    else:
        byte_stream = io.BytesIO(bytes(string, encoding=encoding))
        return byte_stream

def print_list_of_token_lists(lst, header=None):
    """Used for debugging output."""
    print()
    if header is None:
        header = "List of token lists:"
    print(header)
    for l in lst:
        print(l)
        print()
    print("\n")

#
# Token class.
#

ignored_types_set = {tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE,
                     tokenize.COMMENT}

class Token(object):
    """Represents a token from the Python tokenizer.

    The tokens are mutable via changing the named attributes such as `type` and
    `string`.  Accessing the `token_tuple` property or converting to type `tuple`
    returns a tuple of the current values (the format Python's `untokenize`
    function expects).  The `original_string` attribute keeps the string the
    token was created with.  If `comment_out_continuations` is set then `to_source`
    adds a pound sign to any lines before the token with only a backslash."""

    def __init__(self, token_iterable, nesting_level=None, filename=None,
                 compat_mode=False):
        """Pass in an iterable which produces the token elements.  The `nesting_level`
        and `filename` can optionally be set and will simply be saved as attributes.

        If `compat_mode` is true then the tokenizer compatability mode is used.
        This only uses the first two token components, type and string.  The
        default is false, and full mode is used with the full five components."""
        if compat_mode:
            token_elements = []
            for count, t in enumerate(token_iterable):
                token_elements.append(t)
                if count == 2:
                    break
            token_elements += [None]*3
        else:
            token_elements = [t for t in token_iterable]
        self.type = token_elements[0]
        self.string = token_elements[1]
        self.original_string = self.string
        self.comment_out_continuations = False # For backslash-only lines before it.
        self.start = token_elements[2]
        self.end = token_elements[3]
        self.line = token_elements[4]
        self.type_name = tok_name[self.type]
        self.nesting_level = nesting_level
        self.filename = filename
        self.compat_mode = compat_mode

    @property
    def value(self):
        """The `value` property is an alias for the `string` attribute."""
        return self.string

    @value.setter
    def value(self, value):
        self.string = value

    @property
    def token_tuple(self):
        if self.compat_mode:
            current_tuple = (self.type, self.string)
        else:
            current_tuple = (self.type, self.string, self.start, self.end, self.line)
        return current_tuple

    def to_whitespace(self, empty=False, strip_nl=False, strip_comments=False,
                      continue_lines=False):
        """Convert the string or value of the token to a string of spaces of
        the same length as the original string.  Line breaks inside multi-line
        strings are kept.

        If `empty` is true then an empty string is used for the replacement.

        If `strip_nl` is true then NL tokens (non-logical line breaks) are also
        removed (converted to empty strings).

        If `continue_lines` is true then any line breaks which are not removed are
        converted to backslash line continuations, for code which is no longer
        inside brackets or a string."""
        if strip_nl and self.type == tokenize.NL:
            self.string = ""
            return
        if continue_lines and self.type == tokenize.NL:
            self.string = "\\" + self.string
            return
        if strip_comments and self.type == tokenize.COMMENT:
            self.string = ""
            return
        if self.type in ignored_types_set:
            return
        self.string = re.sub(r"[^\r\n]", "" if empty else " ", self.string)
        if continue_lines:
            self.string = re.sub(r"\r?\n", r"\\\g<0>", self.string)

    def is_op(self, *strings):
        """Return true if the token is an operator token with one of the strings
        `strings`.  Tokens of other types can have the same strings, such as the
        text parts of f-strings in Python 3.12 and later."""
        return self.type == tokenize.OP and self.string in strings

    def __tuple__(self):
        return self.token_tuple

    def __repr__(self):
        return self.simple_repr()
        # The __repr__ is used when lists of tokens are printed, and below is
        # standard but doesn't look very good in that situation.
        #return "Token({0})".format(self.token_tuple) #

    def __str__(self):
        return self.simple_repr()

    def simple_repr(self):
        return "<{0}, {1}, {2}>".format(self.type_name, self.type, repr(self.string))

    def full_repr(self):
        return "<{0}, {1}, {2}, {3}, {4}, {5}>".format(self.type_name, self.type,
                                   repr(self.string), self.start, self.end, self.line)

#
# TokenList class.
#

class TokenList(object):
    """Class for a list of `Token` objects.  The interface is similar to that of
    strings, but the objects are lists of tokens."""
    nest_open = {"(", "[", "{"}
    nest_close = {")", "]", "}"}

    def __init__(self, *iterables, **kwargs):
        """Pass in any number of iterables which return tokens.  They are used
        sequentially to initialize the `TokenList`.  The tokens returned by
        these iterators can be either `Token` instances or iterables of token
        elements.

        The keyword `filename=filename.py` can be set to read from a file, in
        which case any iterables are ignored.

        The keyword `code_string` can be set to read from a string, in
        which case any iterables are ignored.

        The keyword `encoding` can be passed in to save as the unicode encoding.
        The default is UTF-8.

        The keyword `compat_mode` can be used to create tokens in the
        tokenizer's compatability mode (two-element token tuples) rather than
        the default full mode (five-element token tuples).

        Nesting levels are currently only set when reading from a string or
        file.  Nesting levels start at zero and increase on any operator token in
        `nest_open` (class attribute above) and decrease just after any
        operator token in `nest_close`."""
        if "encoding" in kwargs:
            self.encoding = kwargs["encoding"]
        else:
            self.encoding = "utf-8"

        if "compat_mode" in kwargs and kwargs["compat_mode"]:
            self.compat_mode = True
        else:
            self.compat_mode = False
        self.added_final_newline = False
        self.source_lines = None

        if "filename" in kwargs:
            self.read_from_file(kwargs["filename"])
        elif "code_string" in kwargs:
            self.read_from_string(kwargs["code_string"])
        else:
            self.set_from_iterables(*iterables)

    def set_from_iterables(self, *iterables, **kwargs):
        """Pass in any number of iterables.  Each each must iterate to produce
        either token tuples or `Token` instances.

        Keyword options are `encoding` and `compat_mode`."""
        self.source_lines = None # There is no source code to keep.
        if "encoding" in kwargs:
            self.encoding = kwargs["encoding"]
        else:
            self.encoding = "utf-8"
        if "compat_mode" in kwargs:
            if kwargs["compat_mode"]:
                self.compat_mode = True
            else:
                self.compat_mode = False
        self.token_list = []
        for t_iter in iterables:
            tokens = [t for t in t_iter]
            if not tokens:
                continue
            if not isinstance(tokens[0], Token):
                tokens = [Token(t, compat_mode=self.compat_mode) for t in tokens]
            self.token_list += tokens

    def read_from_file(self, filename, encoding="utf-8", compat_mode=False):
        """Read the file `filename` and return a list of tuples containing
        a token and its nesting level."""
        # Nesting level is only ever set here and `read_from_string`, nowhere else as of now.
        self.encoding = encoding
        if compat_mode:
            self.compat_mode = compat_mode
        with contextlib.closing(get_textfile_stream(filename, encoding)) as stream:
            self.read_from_readline_interface(stream.readline, filename, compat_mode=compat_mode)
        # Use the encoding the tokenizer found from a coding comment or BOM, if any.
        if self.token_list and self.token_list[0].type_name == "ENCODING":
            self.encoding = self.token_list[0].string

    def read_from_string(self, code_string, encoding="utf-8", compat_mode=False):
        """Read from the string `code_string` and return a list of tuples containing
        a token and its nesting level."""
        # Nesting level is only ever set here and `read_from_file`, nowhere else as of now.
        self.encoding = encoding
        if compat_mode:
            self.compat_mode = compat_mode
        with contextlib.closing(get_string_stream(code_string, encoding)) as stream:
            return self.read_from_readline_interface(stream.readline, compat_mode=compat_mode)

    def read_from_readline_interface(self, readline, filename=None, compat_mode=False):
        """Read from an object implementing the `readline` interface. Return a
        list of tuples containing a token and its nesting level."""
        # Todo: Compat mode arg handling could be cleaned up in this method and class.
        if compat_mode:
            self.compat_mode = compat_mode
        self.added_final_newline = False
        lines = []

        def readline_with_final_newline():
            """Read a line, adding a newline if the last line lacks one."""
            # Untokenize in Python 3.8 and earlier can fail without a final newline.
            line = readline()
            if line and line[-1:] not in (b"\n", "\n"):
                self.added_final_newline = True
                line += b"\n" if isinstance(line, bytes) else "\n"
            lines.append(line)
            return line

        tok_generator = call_tokenize(readline_with_final_newline)

        self.token_list = []
        nesting_level = 0
        lower_nest_level = False
        for tok in tok_generator:
            if lower_nest_level:
                nesting_level -= 1
                lower_nest_level = False
            # Only count operators, since f-string parts like `{{` can also match.
            if tok[0] == tokenize.OP and tok[1] in self.nest_open:
                nesting_level += 1
            elif tok[0] == tokenize.OP and tok[1] in self.nest_close:
                lower_nest_level = True # Lower for next token.

            self.token_list.append(Token(tok, nesting_level=nesting_level,
                           filename=filename, compat_mode=self.compat_mode))

        # Keep the source lines as text for `to_source`, decoded the same way as by
        # the tokenizer so that the token positions index into them.
        self.source_encoding = self.encoding
        if self.token_list and self.token_list[0].type_name == "ENCODING":
            self.source_encoding = self.token_list[0].string
        if lines and lines[0][:3] == codecs.BOM_UTF8:
            lines[0] = lines[0][3:] # The tokenizer also removes any BOM.
            self.source_encoding = "utf-8" # So that `to_source` does not restore it.
        self.source_lines = [line.decode(self.source_encoding)
                             if isinstance(line, bytes) else line for line in lines]

    def untokenize(self, encoding=None):
        """Convert the current list of tokens into a code string and return it.
        If no `encoding` is supplied the one stored with the list from when
        it was created is used."""
        if not encoding:
            encoding = self.encoding
        if not self.token_list:
            raise StripHintsException("Attempt to untokenize when the `TokenList`"
                          " instance has not been initialized with any tokens.")
        token_tuples = [t.token_tuple for t in self.token_list]
        result = tokenize.untokenize(token_tuples)
        if version == 2: # Decoding below causes a unicode error in Python 2.
            return result
        decoded_result = result if isinstance(result, str) else result.decode(encoding)
        if self.added_final_newline and decoded_result.endswith("\n"):
            decoded_result = decoded_result[:-1] # Remove the newline added when reading.
        return decoded_result

    def to_source(self, drop_space_before_emptied=False):
        """Return the original source code with the current strings of any modified
        tokens substituted in.  The text of unmodified tokens and the whitespace
        between tokens are copied unchanged from the source.  If
        `drop_space_before_emptied` is true, the whitespace before a token whose
        string was changed to empty is also removed, except for line breaks.

        This requires a `TokenList` read from a file or string in full mode,
        since the source code and the token positions are needed."""
        if self.source_lines is None or self.compat_mode:
            raise StripHintsException("The `TokenList` has no source code, since it"
                    " was not read from a file or string in full mode.  The"
                    " `untokenize` method can be used instead.")
        line_offsets = [0]
        for line in self.source_lines:
            line_offsets.append(line_offsets[-1] + len(line))
        source = "".join(self.source_lines)

        def offset(position):
            """Return the offset in `source` of a (row, column) token position."""
            return line_offsets[position[0] - 1] + position[1]

        result = []
        copied_up_to = previous_end = 0
        for t in self.token_list:
            if t.type_name == "ENCODING":
                continue # Its position is not in the source.
            start, end = offset(t.start), offset(t.end)
            if t.string != t.original_string:
                copy_end, continuations = start, ""
                if drop_space_before_emptied and not t.string:
                    # Drop the whitespace after the previous token, but keep any
                    # backslash line continuations in it so lines are not joined.
                    copy_end = previous_end
                    continuations = "".join(re.findall(r"\\\r?\n",
                                                       source[previous_end:start]))
                copied = source[copied_up_to:copy_end]
                if t.comment_out_continuations:
                    copied = re.sub(r"(\n[ \t\f]*)(?=\\\r?\n)", r"\1#", copied)
                result += [copied, continuations, t.string]
                copied_up_to = end
            previous_end = end
        result.append(source[copied_up_to:])

        result = "".join(result)
        # A string with a coding comment for another encoding was decoded with that
        # encoding by the tokenizer, so undo it the same way `untokenize` does.
        if self.source_encoding != self.encoding:
            result = result.encode(self.source_encoding).decode(self.encoding)
        if self.added_final_newline and result.endswith("\n"):
            result = result[:-1] # Remove the newline added when reading.
        return result

    def iter_with_skips(self, skip_types=None, skip_type_names=None, skip_values=None):
        """Return an iterator which skips tokens matching the given criteria."""
        for t in self.token_list:
            if skip_types and t.type in skip_types:
                continue
            if skip_type_names and t.type_name in skip_type_names:
                continue
            if skip_values and t.value in skip_values:
                continue
            yield t

    def split(self, token_type_names=None, token_types=None, token_values=None,
              only_nestlevel=None, max_split=None, isolated_separators=False,
              ignore_separators=False, disjunction=True, no_empty=False,
              sep_on_left=False, return_splits=False):
        """Split a list of tokens (with nesting info) into separate `TokenList`
        instances.  Returns a list of the instances.

        Lists of properties (type names, types, or values) of the tokens to
        split on are passed to the method.  The resulting splits will be on
        tokens which satisfy any of the criteria.  If `disjunction` is false
        then the conjunction of the lists that are passed is used instead (but
        disjunction is still used within any list since those properties are
        mutually exclusive).  For example, operator tokens with certain values
        can be selected with `token_types` and `token_values`.

        Separators are part of the `TokenList` to the right unless
        `sep_on_left` is true.  If `isolated_separators` is true separators are
        placed in their own `TokenList` instances.  They can also be ignored.

        If `return_splits` is true then two values are returned: the list of
        token lists and a list of tokens where splits were made."""
        # Would be nice to split on sequences, too, with skipping.
        result = []
        splits = []
        i = -1
        last_split = 0
        num_splits = 0
        while True:
            i += 1
            if i == len(self.token_list) or (max_split and num_splits >= max_split):
                final_piece = self.token_list[last_split:]
                result.append(TokenList(final_piece))
                break

            tok = self.token_list[i]
            if only_nestlevel is not None and tok.nesting_level != only_nestlevel:
                continue
            if disjunction:
                do_split = ((token_type_names and tok.type_name in token_type_names)
                           or (token_types and tok.type in token_types)
                           or (token_values and tok.value in token_values))
            else: # Conjunction of the criteria that were passed.
                do_split = ((token_type_names or token_types or token_values)
                           and (not token_type_names or tok.type_name in token_type_names)
                           and (not token_types or tok.type in token_types)
                           and (not token_values or tok.value in token_values))
            if do_split:
                num_splits += 1
                splits.append(self.token_list[i])
                if ignore_separators:
                    result.append(TokenList(self.token_list[last_split:i]))
                    last_split = i + 1
                elif isolated_separators:
                    result.append(TokenList(self.token_list[last_split:i]))
                    result.append(TokenList(self.token_list[i:i+1]))
                    last_split = i + 1
                elif sep_on_left: # Separator on left piece.
                    result.append(TokenList(self.token_list[last_split:i+1]))
                    last_split = i + 1
                else: # Separator on the right piece.
                    result.append(TokenList(self.token_list[last_split:i]))
                    last_split = i
        if no_empty:
            result = [r for r in result if r]
        if return_splits:
            return result, splits
        return result

    def __getitem__(self, index):
        """Index the individual `Tokens` in the list.  Slices and negative indices are
        allowed.  Slices return `TokenList` objects, while integer indices return
        `Token` instances."""
        if isinstance(index, slice):
            return TokenList(self.token_list[index.start:index.stop:index.step])
        if index < 0: # Handle negative indices.
            index += len(self)
        return self.token_list[index]

    def __add__(self, token_list_instance):
        return TokenList(self.token_list, token_list_instance.token_list)

    def __iadd__(self, token_list_instance):
        self.token_list.extend(token_list_instance.token_list)
        return self

    def __iter__(self):
        for t in self.token_list:
            yield t

    def __len__(self):
        return len(self.token_list)

    def __repr__(self):
        return "TokenList({0})".format(self.token_list)

    def __str__(self):
        return self.simple_repr()

    def simple_repr(self):
        combo = "\n".join(t.simple_repr() for t in self.token_list)
        if not self.token_list:
            return "TokenList([])"
        return "TokenList([\n{0}\n])".format(combo)

    def full_repr(self):
        combo = "\n".join(t.full_repr() for t in self.token_list)
        if not self.token_list:
            return "TokenList([])"
        return "TokenList([\n{0}\n])".format(combo)


#
# Exceptions.
#

class StripHintsException(Exception):
    pass

#
# Run as script, simple test.
#

if __name__ == "__main__":

    tokens = TokenList(filename=sys.argv[1])
    print("Untokenized tokens:", tokens.untokenize())

