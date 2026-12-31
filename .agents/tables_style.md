### Table Example

The frame below is the app's one outline. `card_style.md` says what else may have it.

A table that's wider than its place scrolls sideways inside its frame (`overflow-x-auto`). That's right, also when a narrow window hides the last columns: don't pin a column to keep it in view, and don't report it in a review. The one exception is the Compare page, which pins its row labels.

Here's an example of our table styling:

```
<div class="overflow-x-auto rounded-lg border">
  <table class="table">
    <thead>
      <tr>
        <th>Header 1</th>
        <th>Header 2</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Content 1</td>
        <td>Content 1</td>
      </tr>
    </tbody>
  </table>
</div>
```
